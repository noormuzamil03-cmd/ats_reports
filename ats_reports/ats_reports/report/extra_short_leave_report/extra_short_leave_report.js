frappe.query_reports["Extra Short Leave Report"] = {
	filters: [
		{ fieldname: "company", label: "Company", fieldtype: "Link", options: "Company" },
		{ fieldname: "department", label: "Department", fieldtype: "Link", options: "Department" },
		{ fieldname: "branch", label: "Branch", fieldtype: "Link", options: "Branch" },
		{ fieldname: "designation", label: "Designation", fieldtype: "Link", options: "Designation" },
		{ fieldname: "employee", label: "Employee", fieldtype: "Link", options: "Employee" },
		{ fieldname: "status", label: "Status", fieldtype: "Select", options: "Active\nLeft\nInactive\nSuspended\nAll", default: "Active" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (data.is_total) return `<b>${value}</b>`;
		if (["extra_hours", "extra_hm"].includes(column.fieldname)) {
			value = `<span style="color: var(--red-500); font-weight: 600;">${value}</span>`;
		}
		return value;
	},
	onload(report) {
		report.page.add_inner_button(__("Print"), () => extra_short_leave_print(report)).addClass("btn-primary");
	},
};

function extra_short_leave_print(report) {
	const all = report.data || [];
	const rows = all.filter((r) => r && r.employee);
	if (!rows.length) {
		frappe.msgprint(__("Print ke liye koi record nahi hai."));
		return;
	}
	const total = all.find((r) => r && r.is_total) || {};
	const f = report.get_filter_values() || {};
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const n2 = (v) => (v == null || v === "" ? "" : Number(v).toFixed(2));
	const base = frappe.urllib.get_base_url();

	const parts = ["Status: <b>" + e(f.status || "Active") + "</b>"];
	if (f.company) parts.push("Company: <b>" + e(f.company) + "</b>");
	if (f.department) parts.push("Department: <b>" + e(f.department) + "</b>");
	if (f.branch) parts.push("Branch: <b>" + e(f.branch) + "</b>");
	if (f.designation) parts.push("Designation: <b>" + e(f.designation) + "</b>");
	if (f.employee) parts.push("Employee: <b>" + e(f.employee) + "</b>");

	const body = rows.map((r, i) => `
		<tr>
			<td class="c">${i + 1}</td>
			<td>${e(r.employee)}</td>
			<td>${e(r.employee_name)}</td>
			<td>${e(r.department)}</td>
			<td>${e(r.designation)}</td>
			<td>${e(r.branch)}</td>
			<td class="r">${n2(r.allow_hours)}</td>
			<td class="r neg">${n2(r.extra_hours)}</td>
			<td class="c neg">${e(r.extra_hm)}</td>
		</tr>`).join("");

	const html = `<!doctype html><html><head><meta charset="utf-8"><title>Extra Short Leave Report</title>
	<style>
		@page { size: A4 portrait; margin: 12mm; }
		* { box-sizing: border-box; }
		body { font-family: Arial, Helvetica, sans-serif; color: #111; font-size: 11px; margin: 0;
			-webkit-print-color-adjust: exact; print-color-adjust: exact; }
		.head { display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #16233A; padding-bottom: 6px; margin-bottom: 8px; }
		.head img { height: 46px; }
		.title { text-align: right; }
		.title h2 { margin: 0; font-size: 18px; letter-spacing: 1px; color: #16233A; }
		.title div { font-size: 11.5px; margin-top: 3px; }
		table { width: 100%; border-collapse: collapse; }
		thead { display: table-header-group; }
		tr { page-break-inside: avoid; }
		th { background: #16233A; color: #fff; text-align: left; padding: 6px; font-size: 11px; }
		td { padding: 5px 6px; border-bottom: 1px solid #ddd; }
		tbody tr:nth-child(even) td { background: #f5f7fa; }
		tfoot td { font-weight: bold; border-top: 2px solid #16233A; background: #fdecec; }
		.c { text-align: center; } th.c { text-align: center; }
		.r { text-align: right; } th.r { text-align: right; }
		.neg { color: #c0392b; font-weight: bold; }
		.foot { display: flex; justify-content: space-between; margin-top: 10px; }
		.sign { margin-top: 45px; display: flex; justify-content: space-between; }
		.sign div { width: 30%; border-top: 1px solid #111; text-align: center; padding-top: 3px; }
	</style></head><body>
		<div class="head">
			<img src="${base}/files/atslogo.png" onerror="if(!this.dataset.t){this.dataset.t=1;this.src='${base}/files/ats.jpeg';}else{this.style.display='none';}">
			<div class="title"><h2>EXTRA SHORT LEAVE REPORT</h2><div>${parts.join(" &nbsp;|&nbsp; ")}</div></div>
		</div>
		<table>
			<thead><tr>
				<th class="c" style="width:5%">#</th>
				<th style="width:9%">Emp ID</th>
				<th style="width:22%">Employee Name</th>
				<th style="width:15%">Department</th>
				<th style="width:15%">Designation</th>
				<th style="width:9%">Branch</th>
				<th class="r" style="width:9%">Allow Hours</th>
				<th class="r" style="width:8%">Extra Hrs</th>
				<th class="c">Hrs : Min</th>
			</tr></thead>
			<tbody>${body}</tbody>
			<tfoot><tr>
				<td colspan="6">Total (${rows.length} employees)</td>
				<td class="r"></td>
				<td class="r neg">${n2(total.extra_hours)}</td>
				<td class="c neg">${e(total.extra_hm)}</td>
			</tr></tfoot>
		</table>
		<div class="foot">
			<span>Employees: <b>${rows.length}</b> &nbsp;|&nbsp; Total extra hours: <b>${n2(total.extra_hours)}</b></span>
			<span>Printed on ${e(frappe.datetime.str_to_user(frappe.datetime.now_datetime()))}</span>
		</div>
		<div class="sign"><div>Prepared By</div><div>HR Manager</div><div>Approved By</div></div>
	</body></html>`;

	const old = document.getElementById("xsl-print-frame");
	if (old) old.remove();
	const frame = document.createElement("iframe");
	frame.id = "xsl-print-frame";
	frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;";
	document.body.appendChild(frame);
	const doc = frame.contentWindow.document;
	doc.open();
	doc.write(html);
	doc.close();
	setTimeout(() => { frame.contentWindow.focus(); frame.contentWindow.print(); }, 1200);
}