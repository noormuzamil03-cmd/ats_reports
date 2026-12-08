# Attendance Audit Report: "Run Tool" button
# Fixes the Absent attendance of ONE day for employees who have both an IN and an OUT punch that day.
#
#   * A new Present attendance is created with in/out time, working hours, late entry and check-in
#     links; the old Absent one is cancelled and deleted (overtime, late and sandwich hooks run as usual)
#   * Not touched (listed in the result instead): leave / attendance request, active Extended Hours
#     employees, and doubtful records (very late, too few or too many hours)
#   * "Preview only" saves nothing, it only lists what would change
#
# The work runs as a background job (long queue); a result dialog opens in the browser when it ends.

import frappe
from frappe.utils import add_to_date, get_datetime, getdate, to_timedelta

ROLES = ["System Manager", "HR Manager"]
EVENT = "attendance_audit_tool_done"
MAX_LATE_MIN = 300  # later than this many minutes after shift start = punch belongs to another shift, skip
MIN_REVIEW_HOURS = 4  # fewer hours than this, or more than MAX_REVIEW_HOURS: left for manual review
MAX_REVIEW_HOURS = 13
JOB = "ats_reports.ats_reports.report.attendance_audit_report.attendance_audit_tool.process_day"


@frappe.whitelist()
def run_tool(date, preview=0):
	frappe.only_for(ROLES)
	if not date:
		frappe.throw("Date is required.")
	day = getdate(date)
	frappe.enqueue(
		JOB,
		queue="long",
		timeout=3600,
		date=str(day),
		preview=int(preview),
		user=frappe.session.user,
	)
	return {"queued": str(day), "preview": int(preview)}


def process_day(date, preview=0, user=None):
	"""Background job: the result reaches the browser through a realtime event."""
	preview = int(preview)
	day = getdate(date)
	result = {"date": str(day), "preview": preview, "counts": {}, "lines": [], "review": [], "error": ""}
	try:
		_process(day, preview, result)
	except Exception:
		frappe.db.rollback()
		result["error"] = frappe.get_traceback()[-500:]
		frappe.log_error(title="Attendance Audit Tool failed")
	frappe.publish_realtime(EVENT, result, user=user)
	return result


def _extended_config():
	if not frappe.db.exists("DocType", "Extended Hours Employee"):
		return {}
	return {
		r.employee: r
		for r in frappe.get_all(
			"Extended Hours Employee", filters={"enabled": 1}, fields=["employee", "from_date", "to_date"]
		)
	}


def _extended_active(cfg, day):
	if not cfg:
		return False
	if cfg.from_date and day < getdate(cfg.from_date):
		return False
	if cfg.to_date and day > getdate(cfg.to_date):
		return False
	return True


def _plan(r, day, shifts):
	"""(reason, plan). reason is "" when the record can be fixed."""
	emp = r.employee
	d0 = get_datetime(f"{day} 00:00:00")

	# shift: first tagged IN of the day, else the attendance's, else the employee's default
	tagged = frappe.get_all(
		"Employee Checkin",
		filters={
			"employee": emp,
			"log_type": "IN",
			"time": ["between", [d0, add_to_date(d0, hours=30)]],
			"shift": ["is", "set"],
		},
		fields=["shift"],
		order_by="time asc",
		limit_page_length=1,
	)
	shift = (tagged[0].shift if tagged else None) or r.shift or frappe.db.get_value("Employee", emp, "default_shift")
	sh = shifts.get(shift)

	start, lo, hi, grace = None, d0, add_to_date(d0, days=1), 0
	if sh and sh.start_time is not None:
		start = d0 + to_timedelta(sh.start_time)
		lo, hi = add_to_date(start, hours=-1), add_to_date(start, hours=20)
		grace = int(sh.late_entry_grace_period or 0)

	logs = frappe.get_all(
		"Employee Checkin",
		filters={"employee": emp, "time": ["between", [lo, hi]]},
		fields=["name", "time", "log_type"],
		order_by="time asc",
		limit_page_length=0,
	)
	first = next((l.time for l in logs if l.log_type == "IN"), None)
	last_out = None
	for l in logs:
		if l.log_type == "OUT" and first and l.time > first:
			last_out = l.time
	if not first or not last_out:
		return "No IN/OUT pair", None

	late, late_min = False, 0
	if start:
		late = first > add_to_date(start, minutes=grace)
		if late:
			in_t = first.replace(microsecond=0)
			late_min = int((in_t - start).total_seconds() // 60)
		else:
			in_t = start
	else:
		in_t = first.replace(minute=0, second=0, microsecond=0) if first.minute < 30 else first
	if late_min > MAX_LATE_MIN:
		return "Too late (over 5 hours after shift start)", None

	out_t = last_out.replace(minute=0, second=0, microsecond=0) if last_out.minute < 30 else last_out
	wh = round((out_t - in_t).total_seconds() / 3600, 2)
	min_h = 2 if frappe.db.get_value("Employee", emp, "custom_allow_overtime") else 4
	if wh < min_h:
		return "Hours below minimum", None

	plan = {
		"shift": shift,
		"in_t": in_t,
		"out_t": out_t,
		"wh": wh,
		"late": late,
		"late_min": late_min,
		"logs": logs,
	}
	if wh > MAX_REVIEW_HOURS or wh < MIN_REVIEW_HOURS:
		return "REVIEW", plan
	return "", plan


def _desc(r, plan):
	return (
		f"{r.employee} {r.employee_name or ''} | {plan['shift'] or 'no-shift'} | "
		f"{plan['in_t']:%H:%M} - {plan['out_t']:%d-%m %H:%M} | {plan['wh']}h"
		+ (f" | late {plan['late_min']} min" if plan["late_min"] else "")
	)


def _process(day, preview, result):
	counts = result["counts"]

	def count(key):
		counts[key] = counts.get(key, 0) + 1

	absents = frappe.get_all(
		"Attendance",
		filters={"docstatus": 1, "status": "Absent", "attendance_date": day},
		fields=["name", "employee", "employee_name", "shift", "leave_application", "attendance_request"],
		order_by="employee asc, creation asc",
		limit_page_length=0,
	)
	shifts = {s.name: s for s in frappe.get_all("Shift Type", fields=["name", "start_time", "late_entry_grace_period"])}
	extended = _extended_config()
	fixed_employees = set()
	result["absent_total"] = len(absents)

	for r in absents:
		emp = r.employee
		if emp in fixed_employees:
			# duplicate Absent of an employee already fixed today
			if not preview:
				frappe.get_doc("Attendance", r.name).cancel()
				frappe.delete_doc("Attendance", r.name, force=1)
				frappe.db.commit()  # nosemgrep
			count("Duplicate Absent removed" if not preview else "Duplicate Absent (will be removed)")
			continue
		if _extended_active(extended.get(emp), day):
			count("Extended Hours employee (handled separately)")
			continue
		if r.leave_application or r.attendance_request:
			count("Leave / attendance request")
			continue

		reason, plan = _plan(r, day, shifts)
		if reason == "REVIEW":
			result["review"].append(_desc(r, plan))
			count("REVIEW (check manually)")
			continue
		if reason:
			count(reason)
			continue

		if preview:
			result["lines"].append(_desc(r, plan))
			fixed_employees.add(emp)
			count("Will be fixed")
			continue

		try:
			frappe.get_doc("Attendance", r.name).cancel()
			frappe.db.set_value("Employee Checkin", {"attendance": r.name}, "attendance", None)
			frappe.delete_doc("Attendance", r.name, force=1)
			new = frappe.new_doc("Attendance")
			new.employee = emp
			new.attendance_date = day
			new.company = frappe.db.get_value("Employee", emp, "company")
			new.status = "Present"
			if plan["shift"]:
				new.shift = plan["shift"]
			new.in_time = plan["in_t"]
			new.out_time = plan["out_t"]
			new.working_hours = plan["wh"]
			new.late_entry = 1 if plan["late"] else 0
			new.custom_late_minutes = plan["late_min"]
			new.insert(ignore_permissions=True)
			new.submit()
			for l in plan["logs"]:
				frappe.db.set_value("Employee Checkin", l.name, "attendance", new.name, update_modified=False)
			ot = frappe.db.get_value("Attendance", new.name, "custom_overtime")
			result["lines"].append(_desc(r, plan) + f" | ot {ot}")
			fixed_employees.add(emp)
			count("Fixed")
			frappe.db.commit()  # nosemgrep
		except Exception as e:
			frappe.db.rollback()
			result["lines"].append(f"ERROR {emp}: {str(e)[:120]}")
			count("Error")
