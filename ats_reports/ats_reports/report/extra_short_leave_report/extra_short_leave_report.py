# Extra Short Leave Report
# Woh employees jin ki "Allow Hours For Leave" (custom_allow_hours_for_leave) minus mein hai,
# yaani jitne short leave ghante allow thay us se ziada le chuke hain.
# Sab se ziada minus wala upar.

import frappe
from frappe import _
from frappe.utils import flt


def short_dept(name):
    return str(name).rsplit(" - ", 1)[0] if name else ""


ALLOWED_HOURS = 8  # har employee ke liye allow short leave ghante


def hm(hours):
    """-3.32 -> -3h 19m"""
    m = int(round(abs(flt(hours)) * 60))
    return f"{'-' if flt(hours) < 0 else ''}{m // 60}h {m % 60:02d}m"


def get_columns():
    return [
        {"fieldname": "employee", "label": _("Employee ID"), "fieldtype": "Link", "options": "Employee", "width": 110},
        {"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 200},
        {"fieldname": "department", "label": _("Department"), "fieldtype": "Data", "width": 150},
        {"fieldname": "designation", "label": _("Designation"), "fieldtype": "Data", "width": 150},
        {"fieldname": "branch", "label": _("Branch"), "fieldtype": "Data", "width": 110},
        {"fieldname": "allow_hours", "label": _("Allow Hours For Leave"), "fieldtype": "Float", "precision": 2, "width": 160},
        {"fieldname": "extra_hours", "label": _("Extra Hours Taken"), "fieldtype": "Float", "precision": 2, "width": 140},
        {"fieldname": "extra_hm", "label": _("Extra (Hrs : Min)"), "fieldtype": "Data", "width": 120},
    ]


def execute(filters=None):
    filters = frappe._dict(filters or {})

    # Field Data (text) type ka hai, is liye database mein "< 0" sahi kaam nahi karta
    # (khaali value bhi aa jati hai). Har value ko number bana kar Python mein check karte hain.
    emp_filters = {"custom_allow_hours_for_leave": ["not in", ["", "0", "0.0", "0.00"]]}
    emp_filters["status"] = filters.status or "Active"
    if emp_filters["status"] == "All":
        emp_filters.pop("status")
    for f in ("company", "department", "branch", "designation"):
        if filters.get(f):
            emp_filters[f] = filters.get(f)
    if filters.get("employee"):
        emp_filters["name"] = filters.employee

    rows = frappe.get_all(
        "Employee",
        filters=emp_filters,
        fields=["name", "employee_name", "department", "designation", "branch", "custom_allow_hours_for_leave"],
        order_by="name asc",
        limit_page_length=0,
    )
    rows = [r for r in rows if flt(r.custom_allow_hours_for_leave) < 0]
    rows.sort(key=lambda r: flt(r.custom_allow_hours_for_leave))

    data = []
    for r in rows:
        hrs = flt(r.custom_allow_hours_for_leave, 2)
        data.append({
            "employee": r.name,
            "employee_name": r.employee_name,
            "department": short_dept(r.department),
            "designation": r.designation,
            "branch": r.branch,
            "allow_hours": ALLOWED_HOURS,
            "extra_hours": hrs,
            "extra_hm": hm(hrs),
        })

    total = flt(sum(d["extra_hours"] for d in data), 2)
    report_summary = [
        {"value": len(data), "label": _("Employees"), "datatype": "Int", "indicator": "Red"},
        {"value": total, "label": _("Total Extra Hours"), "datatype": "Float", "indicator": "Orange"},
    ]
    if data:
        data.append({
            "employee_name": _("Total"),
            "extra_hours": total,
            "extra_hm": hm(total),
            "is_total": 1,
        })
    return get_columns(), data, None, None, report_summary