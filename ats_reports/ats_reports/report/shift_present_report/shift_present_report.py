# Shift Present Report (sirf Employee Checkin se) - Shift Absent Report ka ulat
# Employee ki shift: pichle 30 din ki aakhri check-in wali shift -> Shift Assignment -> Default Shift
# Har Shift Type alag. Shift filter khali = sari shifts, warna sirf woh shift.
# Subah wali shift (Shift A group): selected date ko (start - 4 ghante) se (end + 4 ghante) tak koi punch = present
# Shaam / raat wali shift (Shift B group, start 14:00 ke baad ya end agle din): pichle din ki duty dekhi jaati hai
# Leave / holiday ke din bhi punch ho to present aata hai (status mein likha hota hai).

from datetime import datetime, time, timedelta

import frappe
from frappe.utils import flt, getdate, nowdate

NO_SHIFT = "No Shift"


def short_dept(name):
    return str(name).rsplit(" - ", 1)[0] if name else ""


def emp_num(emp):
    num = "".join(ch for ch in str(emp or "") if ch.isdigit())
    return int(num) if num else 10 ** 9


def to_time(v):
    if isinstance(v, timedelta):
        return (datetime.min + v).time()
    if isinstance(v, time):
        return v
    return None


def shift_map(day):
    """employee -> us din ki Shift Assignments [(start_date, shift)] (aik employee ki kai ho sakti hain)"""
    out = {}
    for a in frappe.get_all(
        "Shift Assignment",
        filters={"docstatus": 1, "status": "Active", "start_date": ["<=", day]},
        fields=["employee", "shift_type", "start_date", "end_date"],
        limit_page_length=0,
    ):
        if not a.end_date or getdate(a.end_date) >= day:
            out.setdefault(a.employee, []).append((getdate(a.start_date), a.shift_type))
    return out


def pick_shift(emp, assigns, punch_shift, default_shift):
    """1) check-in par likhi aakhri shift  2) akeli Shift Assignment  3) sab se nayi Assignment  4) Default Shift"""
    if punch_shift.get(emp):
        return punch_shift[emp]
    lst = assigns.get(emp) or []
    if lst:
        return sorted(lst, key=lambda x: x[0])[-1][1]
    return default_shift


def last_punch_shift(day):
    """employee -> pichle 30 din ki aakhri check-in par likhi shift"""
    out = {}
    for c in frappe.db.sql(
        """select employee, shift from `tabEmployee Checkin`
           where time >= %s and time < %s and ifnull(shift, '') != '' order by time""",
        (f"{day - timedelta(days=30)} 00:00:00", f"{day + timedelta(days=1)} 00:00:00"),
        as_dict=True,
    ):
        out[c.employee] = c.shift
    return out


def leave_holiday(day, employees, company_lists):
    """(leave wale, holiday wale) employees us din"""
    leave = set(frappe.get_all(
        "Leave Application",
        filters={"docstatus": 1, "status": "Approved", "from_date": ["<=", day], "to_date": [">=", day]},
        pluck="employee", limit_page_length=0,
    ))
    holiday_lists = set(frappe.db.sql_list("select parent from `tabHoliday` where holiday_date = %s", (day,)))
    holiday = set()
    for e in employees:
        hl = e.holiday_list or company_lists.get(e.company)
        if hl and hl in holiday_lists:
            holiday.add(e.name)
    return leave, holiday


def execute(filters=None):
    filters = frappe._dict(filters or {})
    today = getdate(filters.date or nowdate())
    yesterday = today - timedelta(days=1)
    want = filters.get("shift")

    # Shift Types: naam -> (start, end, raat wali?)
    shifts = {}
    for s in frappe.get_all("Shift Type", fields=["name", "start_time", "end_time"], limit_page_length=0):
        st, et = to_time(s.start_time), to_time(s.end_time)
        night = bool(st and ((et and et <= st) or st >= time(14, 0)))
        shifts[s.name] = (st, et, night)

    emp_filters = {"status": "Active"}
    for f in ("department", "branch", "company"):
        if filters.get(f):
            emp_filters[f] = filters.get(f)
    employees = frappe.get_all(
        "Employee",
        filters=emp_filters,
        fields=["name", "employee_name", "department", "designation", "company", "holiday_list",
                "default_shift", "date_of_joining", "relieving_date"],
        limit_page_length=0,
    )
    company_lists = {c.name: c.default_holiday_list for c in
                     frappe.get_all("Company", fields=["name", "default_holiday_list"], limit_page_length=0)}

    def active_on(e, day):
        if e.date_of_joining and getdate(e.date_of_joining) > day:
            return False
        if e.relieving_date and getdate(e.relieving_date) < day:
            return False
        return True

    assign_today = shift_map(today)
    assign_yday = shift_map(yesterday)
    punch_shift = last_punch_shift(today)

    # employee ko us ki shift ke group mein daalo
    groups = {}
    if want:
        groups[want] = []
    for e in employees:
        sh = pick_shift(e.name, assign_today, punch_shift, e.default_shift)
        if sh in shifts and shifts[sh][2]:
            sh = pick_shift(e.name, assign_yday, punch_shift, e.default_shift)
        if sh not in shifts:
            sh = NO_SHIFT
        if want and sh != want:
            continue
        groups.setdefault(sh, []).append(e)

    data = []
    counts = {}
    for sh, emps in groups.items():
        st, et, night = shifts.get(sh, (None, None, False))
        day = yesterday if night else today
        emps = [e for e in emps if active_on(e, day)]
        if not emps:
            counts[sh] = (0, day, night)
            continue
        if st and et:
            s_start = datetime.combine(day, st)
            s_end = datetime.combine(day, et)
            if s_end <= s_start:
                s_end += timedelta(days=1)
            w_from, w_to = s_start - timedelta(hours=4), s_end + timedelta(hours=4)
        else:
            w_from = datetime.combine(day, time(0, 0))
            w_to = w_from + timedelta(days=1)

        # is window mein har employee ka pehla aur aakhri punch
        punches = {
            r.employee: r
            for r in frappe.db.sql(
                """select employee, min(time) as first_in, max(time) as last_out, count(*) as n
                   from `tabEmployee Checkin` where time >= %s and time < %s group by employee""",
                (w_from, w_to),
                as_dict=True,
            )
        }
        leave, holiday = leave_holiday(day, emps, company_lists)
        n = 0
        for e in emps:
            p = punches.get(e.name)
            if not p:
                continue
            hours = 0
            if p.n > 1 and p.last_out and p.first_in:
                hours = round((p.last_out - p.first_in).total_seconds() / 3600, 2)
            status = "Present"
            if e.name in holiday:
                status = "Present (Holiday)"
            elif e.name in leave:
                status = "Present (On Leave)"
            data.append({
                "employee": e.name,
                "employee_name": e.employee_name,
                "department": short_dept(e.department),
                "designation": e.designation,
                "shift": sh,
                "date": day,
                "in_time": p.first_in.strftime("%H:%M") if p.first_in else "",
                "out_time": p.last_out.strftime("%H:%M") if p.n > 1 and p.last_out else "",
                "hours": flt(hours),
                "punches": p.n,
                "status": status,
                "grp": "B" if night else "A",
            })
            n += 1
        counts[sh] = (n, day, night)

    # Employee ID ke hisaab se chhote se bara
    data.sort(key=lambda r: (emp_num(r["employee"]), str(r["employee"])))

    summary = []
    for sh in sorted(counts, key=lambda x: (x == NO_SHIFT, x)):
        n, day, night = counts[sh]
        label = f"{sh} present ({day.strftime('%d-%m-%Y')}{' night' if night else ''})"
        summary.append({"label": label, "value": n, "datatype": "Int",
                        "indicator": "blue" if night else "green"})
    return get_columns(), data, None, None, summary


def get_columns():
    return [
        {"label": "Employee", "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 110},
        {"label": "Employee Name", "fieldname": "employee_name", "fieldtype": "Data", "width": 190},
        {"label": "Department", "fieldname": "department", "fieldtype": "Data", "width": 150},
        {"label": "Designation", "fieldname": "designation", "fieldtype": "Data", "width": 140},
        {"label": "Shift", "fieldname": "shift", "fieldtype": "Data", "width": 120},
        {"label": "Date", "fieldname": "date", "fieldtype": "Date", "width": 100},
        {"label": "In", "fieldname": "in_time", "fieldtype": "Data", "width": 70},
        {"label": "Out", "fieldname": "out_time", "fieldtype": "Data", "width": 70},
        {"label": "Hours", "fieldname": "hours", "fieldtype": "Float", "precision": 2, "width": 75},
        {"label": "Punches", "fieldname": "punches", "fieldtype": "Int", "width": 75},
        {"label": "Status", "fieldname": "status", "fieldtype": "Data", "width": 150},
    ]