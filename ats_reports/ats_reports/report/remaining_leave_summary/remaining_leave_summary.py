# Copyright (c) 2026, ATS Synthetic
# Remaining Leave Summary: saal bhar ki allocation - salary slips ki Leave With Pay

import frappe
from frappe.utils import flt, getdate, nowdate


def execute(filters=None):
    filters = frappe._dict(filters or {})
    year = getdate(nowdate()).year
    from_date = str(filters.from_date or f"{year}-01-01")
    to_date = str(filters.to_date or f"{year}-12-31")

    # employees (filters ke hisaab se)
    emp_filters = {}
    if filters.company:
        emp_filters["company"] = filters.company
    if filters.department:
        emp_filters["department"] = filters.department
    if filters.branch:
        emp_filters["branch"] = filters.branch
    if filters.employee:
        emp_filters["name"] = filters.employee
    if not filters.include_left:
        emp_filters["status"] = "Active"

    employees = frappe.get_all(
        "Employee",
        filters=emp_filters,
        fields=["name", "employee_name"],
        order_by="name",
        limit_page_length=0,
    )
    if not employees:
        return get_columns(), []

    emp_ids = [e.name for e in employees]

    # Total Leaves Allocated: is saal se milti julti saari submitted allocations
    allocated = {}
    for r in frappe.db.sql(
        """
        select employee, sum(total_leaves_allocated) as total
        from `tabLeave Allocation`
        where docstatus = 1
            and from_date <= %(to_date)s and to_date >= %(from_date)s
            and employee in %(emps)s
        group by employee
        """,
        {"from_date": from_date, "to_date": to_date, "emps": emp_ids},
        as_dict=True,
    ):
        allocated[r.employee] = flt(r.total)

    # Leaves With Pay: is saal ki submitted salary slips ka custom_leave_with_pay
    lwp = {}
    for r in frappe.db.sql(
        """
        select employee, sum(custom_leave_with_pay) as total
        from `tabSalary Slip`
        where docstatus = 1
            and start_date between %(from_date)s and %(to_date)s
            and employee in %(emps)s
        group by employee
        """,
        {"from_date": from_date, "to_date": to_date, "emps": emp_ids},
        as_dict=True,
    ):
        lwp[r.employee] = flt(r.total)

    data = []
    for e in employees:
        total = allocated.get(e.name, 0)
        used = lwp.get(e.name, 0)
        if not total and not used:
            continue
        data.append(
            {
                "employee": e.name,
                "employee_name": e.employee_name,
                "total_allocated": total,
                "leave_with_pay": used,
                "remaining": total - used,
            }
        )

    return get_columns(), data


def get_columns():
    return [
        {"label": "Employee ID", "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 110},
        {"label": "Employee Name", "fieldname": "employee_name", "fieldtype": "Data", "width": 220},
        {"label": "Total Leaves Allocated", "fieldname": "total_allocated", "fieldtype": "Float", "precision": 1, "width": 170},
        {"label": "Leaves With Pay", "fieldname": "leave_with_pay", "fieldtype": "Float", "precision": 1, "width": 150},
        {"label": "Remaining Leaves", "fieldname": "remaining", "fieldtype": "Float", "precision": 1, "width": 150},
    ]