// Copyright (c) 2026, ATS Synthetic
frappe.query_reports["Remaining Leave Summary"] = {
    filters: [
        { fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company",
          default: frappe.defaults.get_user_default("Company") },
        { fieldname: "from_date", label: __("From Date"), fieldtype: "Date", reqd: 1,
          default: frappe.datetime.year_start() },
        { fieldname: "to_date", label: __("To Date"), fieldtype: "Date", reqd: 1,
          default: frappe.datetime.year_end() },
        { fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Department" },
        { fieldname: "branch", label: __("Branch"), fieldtype: "Link", options: "Branch" },
        { fieldname: "employee", label: __("Employee"), fieldtype: "Link", options: "Employee" },
        { fieldname: "include_left", label: __("Include Left Employees"), fieldtype: "Check" },
    ],

    formatter: function (value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (column.fieldname === "remaining" && data && data.employee) {
            const c = data.remaining < 0 ? "#e03131" : "#2b8a3e";
            value = '<span style="color:' + c + ';font-weight:700">' + value + "</span>";
        }
        return value;
    },
};