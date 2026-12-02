# Attendance Audit Report
# Woh records jahan Attendance "Absent" lagi hai, magar usi din machine par check-in (IN) aur
# check-out (OUT) dono maujood hain. Yani attendance ghalat lag gayi ho sakti hai.
#   - IN/OUT ka pata log_type se chalta hai
#   - jin punches ka log_type khaali ho: us din kam se kam 2 punch hon to pehla = IN, aakhri = OUT
#   - "Minimum hours" (default 4): IN aur OUT mein itna waqt na ho (jaise 07:06 aur 07:09) to woh
#     machine par dobara punch hai, asal kaam nahi; aise records nahi dikhte

import sys

import frappe
from frappe.utils import add_to_date, getdate, nowdate

REPORT = "Attendance Audit Report"


def _block_auto_prepared():
    """Frappe 15.87: report 15 second se zyada chale to Report par khud "Prepared Report" ka tick
    laga deta hai (enable_prepared_report), aur is version mein ise band karne ki setting nahi.
    Frappe tick tabhi lagata hai jab report doc mein prepared_report = 0 ho. Is liye chalte waqt
    usi Report object par (sirf memory mein, database mein kuch save nahi) prepared_report = 1
    kar dete hain, taa ke Frappe tick lagane ka job hi na bheje."""
    frame = sys._getframe(1)
    for _ in range(10):
        if frame is None:
            break
        obj = frame.f_locals.get("self")
        if getattr(obj, "doctype", None) == "Report" and getattr(obj, "name", None) == REPORT:
            obj.prepared_report = 1
            break
        frame = frame.f_back


@frappe.whitelist()
def ensure_live() -> bool:
    """Bachao: agar kabhi tick lag gaya ho to hata do. True = hataya gaya (page reload karein)."""
    if frappe.db.get_value("Report", REPORT, "prepared_report"):
        frappe.db.set_value("Report", REPORT, "prepared_report", 0, update_modified=False)
        frappe.clear_document_cache("Report", REPORT)
        return True
    return False


def short_dept(name):
    return str(name).rsplit(" - ", 1)[0] if name else ""


def hm(seconds):
    m = int(max(seconds or 0, 0) // 60)
    return f"{m // 60}:{m % 60:02d}"


def execute(filters=None):
    _block_auto_prepared()
    filters = frappe._dict(filters or {})
    from_date = getdate(filters.from_date or add_to_date(nowdate(), days=-30))
    to_date = getdate(filters.to_date or nowdate())
    min_hours = float(filters.min_hours if filters.min_hours not in (None, "") else 4)
    if from_date > to_date:
        frappe.throw("From Date, To Date ke baad nahi ho sakti.")

    conditions = ["a.docstatus = 1", "a.status = 'Absent'", "a.attendance_date between %(from_date)s and %(to_date)s"]
    values = {"from_date": from_date, "to_date": to_date}
    for f, col in (("employee", "a.employee"), ("company", "a.company"), ("department", "e.department"),
                   ("branch", "e.branch")):
        if filters.get(f):
            conditions.append(f"{col} = %({f})s")
            values[f] = filters.get(f)

    # 1) Absent attendances (chhoti list)  2) unhi employees ke punches aik query mein  3) Python mein milao.
    # Correlated join se ye kaafi tez hai, is liye report "Prepared Report" ki had tak nahi pohanchti.
    absents = frappe.db.sql(
        f"""
        select a.name as attendance, a.attendance_date, a.employee, a.employee_name, a.shift,
               e.department, e.branch, e.designation
        from `tabAttendance` a
        join `tabEmployee` e on e.name = a.employee
        where {" and ".join(conditions)}
        order by a.attendance_date desc, a.employee
        """,
        values,
        as_dict=True,
    )
    if not absents:
        return get_columns(), [], None, None, []

    employees = list({r.employee for r in absents})
    punches = {}
    for i in range(0, len(employees), 500):  # bohat bari list ho to tukron mein
        for c in frappe.db.sql(
            """
            select employee, time, ifnull(log_type, '') as log_type
            from `tabEmployee Checkin`
            where employee in %(emps)s and time >= %(start)s and time < %(end)s
            """,
            {"emps": tuple(employees[i:i + 500]), "start": from_date, "end": add_to_date(to_date, days=1)},
            as_dict=True,
        ):
            punches.setdefault((c.employee, c.time.date()), []).append(c)

    data = []
    for r in absents:
        logs = punches.get((r.employee, getdate(r.attendance_date)), [])
        if len(logs) < 2:
            continue
        ins = [l.time for l in logs if l.log_type in ("IN", "")]
        outs = [l.time for l in logs if l.log_type in ("OUT", "")]
        has_pair = any(l.log_type == "IN" for l in logs) and any(l.log_type == "OUT" for l in logs)
        has_blank = any(l.log_type == "" for l in logs)
        if not (has_pair or has_blank) or not ins or not outs:
            continue
        first_in, last_out = min(ins), max(outs)
        if last_out <= first_in:
            continue  # IN ke baad OUT hona chahiye
        if (last_out - first_in).total_seconds() < min_hours * 3600:
            continue  # chand minute ka farq = dobara punch, kaam nahi
        data.append({
            "attendance": r.attendance,
            "attendance_date": r.attendance_date,
            "employee": r.employee,
            "employee_name": r.employee_name,
            "department": short_dept(r.department),
            "designation": r.designation,
            "branch": r.branch,
            "shift": r.shift or "",
            "first_in": first_in.strftime("%H:%M"),
            "last_out": last_out.strftime("%H:%M"),
            "hours": hm((last_out - first_in).total_seconds()),
            "punches": len(logs),
            "status": "Absent",
        })

    summary = [
        {"label": "Absent but punched (records)", "value": len(data), "datatype": "Int", "indicator": "Red"},
        {"label": "Employees", "value": len({d["employee"] for d in data}), "datatype": "Int", "indicator": "Orange"},
        {"label": "Days", "value": len({d["attendance_date"] for d in data}), "datatype": "Int", "indicator": "Blue"},
    ]
    return get_columns(), data, None, None, summary


def get_columns():
    return [
        {"label": "Attendance", "fieldname": "attendance", "fieldtype": "Link", "options": "Attendance", "width": 150},
        {"label": "Date", "fieldname": "attendance_date", "fieldtype": "Date", "width": 100},
        {"label": "Employee", "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 110},
        {"label": "Employee Name", "fieldname": "employee_name", "fieldtype": "Data", "width": 190},
        {"label": "Department", "fieldname": "department", "fieldtype": "Data", "width": 140},
        {"label": "Designation", "fieldname": "designation", "fieldtype": "Data", "width": 140},
        {"label": "Branch", "fieldname": "branch", "fieldtype": "Data", "width": 140},
        {"label": "Shift", "fieldname": "shift", "fieldtype": "Data", "width": 100},
        {"label": "First IN", "fieldname": "first_in", "fieldtype": "Data", "width": 80},
        {"label": "Last OUT", "fieldname": "last_out", "fieldtype": "Data", "width": 80},
        {"label": "Hours (h:mm)", "fieldname": "hours", "fieldtype": "Data", "width": 100},
        {"label": "Punches", "fieldname": "punches", "fieldtype": "Int", "width": 80},
        {"label": "Attendance Status", "fieldname": "status", "fieldtype": "Data", "width": 120},
    ]