frappe.query_reports["Attendance Audit Report"] = {
	filters: [
		{ fieldname: "from_date", label: "From Date", fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
		{ fieldname: "to_date", label: "To Date", fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "department", label: "Department", fieldtype: "Link", options: "Department" },
		{ fieldname: "branch", label: "Branch", fieldtype: "Link", options: "Branch" },
		{ fieldname: "employee", label: "Employee", fieldtype: "Link", options: "Employee" },
		{ fieldname: "company", label: "Company", fieldtype: "Link", options: "Company" },
		{ fieldname: "min_hours", label: "Minimum hours (IN to OUT)", fieldtype: "Float", default: 4,
			description: "Is se kam farq (jaise 07:06 aur 07:09) dobara punch hai, kaam nahi" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (column.fieldname === "status") return `<span class="indicator-pill red">${value}</span>`;
		if (["first_in", "last_out"].includes(column.fieldname)) return `<b>${value}</b>`;
		return value;
	},
	onload(report) {
		// "Prepared Report" ka tick khud lag gaya ho to hata kar report seedha chalao
		frappe.xcall("ats_reports.ats_reports.report.attendance_audit_report.attendance_audit_report.ensure_live")
			.then((changed) => { if (changed) window.location.reload(); })
			.catch(() => {});
		report.page.add_inner_button(__("Print"), () => attendance_audit_print(report)).addClass("btn-primary");
		report.page.add_inner_button(__("Run Tool"), () => attendance_audit_run_tool(report)).addClass("btn-warning");

		// show the result when the background job finishes, then refresh the report
		frappe.realtime.off("attendance_audit_tool_done");
		frappe.realtime.on("attendance_audit_tool_done", (r) => attendance_audit_tool_result(report, r));
	},
};

const AUDIT_TOOL = "ats_reports.ats_reports.report.attendance_audit_report.attendance_audit_tool.run_tool";

function attendance_audit_run_tool(report) {
	frappe.prompt(
		[
			{
				fieldname: "date",
				label: __("Date"),
				fieldtype: "Date",
				reqd: 1,
				default: report.get_filter_value("to_date") || frappe.datetime.get_today(),
				description: __("Fixes only this day's Absent records that have both IN and OUT punches"),
			},
			{
				fieldname: "preview",
				label: __("Preview only (no changes are saved)"),
				fieldtype: "Check",
				default: 0,
			},
		],
		(v) => {
			frappe.call({
				method: AUDIT_TOOL,
				args: { date: v.date, preview: v.preview ? 1 : 0 },
				freeze: true,
				freeze_message: __("Starting tool..."),
				callback: () => {
					frappe.show_alert(
						{
							message: __("Tool is running for {0}{1}. The result will appear here when it finishes.", [
								frappe.datetime.str_to_user(v.date),
								v.preview ? __(" (preview only)") : "",
							]),
							indicator: "orange",
						},
						10
					);
				},
			});
		},
		__("Run Tool"),
		__("Run")
	);
}

function attendance_audit_tool_result(report, r) {
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const list = (title, items) =>
		items && items.length
			? `<p><b>${title} (${items.length})</b></p><div style="max-height:260px;overflow:auto;font-family:monospace;font-size:12px;border:1px solid var(--border-color);padding:6px">${items
					.map((x) => e(x))
					.join("<br>")}</div>`
			: "";
	const counts = Object.entries(r.counts || {})
		.map(([k, v]) => `<tr><td>${e(k)}</td><td style="text-align:right"><b>${v}</b></td></tr>`)
		.join("");

	let html = `<p>Date: <b>${e(frappe.datetime.str_to_user(r.date))}</b> &nbsp;|&nbsp; Absent records: <b>${r.absent_total ?? 0}</b>
		${r.preview ? " &nbsp;|&nbsp; <b>PREVIEW (nothing was saved)</b>" : ""}</p>`;
	if (r.error) html += `<p class="text-danger"><b>Error:</b><br><code>${e(r.error)}</code></p>`;
	html += `<table class="table table-bordered table-sm"><tbody>${counts}</tbody></table>`;
	html += list(r.preview ? "Will be fixed" : "Fixed", r.lines);
	html += list("REVIEW: check manually (left unchanged)", r.review);

	frappe.msgprint({
		title: r.preview ? __("Run Tool: Preview") : __("Run Tool: Done"),
		message: html,
		wide: true,
		indicator: r.error ? "red" : r.preview ? "blue" : "green",
	});
	if (!r.preview) report.refresh();
}

function attendance_audit_print(report) {
	const rows = (report.data || []).filter((r) => r && r.attendance);
	if (!rows.length) {
		frappe.msgprint(__("There are no records to print."));
		return;
	}
	const f = report.get_filter_values() || {};
	const e = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const d = (v) => (v ? frappe.datetime.str_to_user(v) : "");
	const base = frappe.urllib.get_base_url();

	let filt = "Period: <b>" + e(d(f.from_date)) + " to " + e(d(f.to_date)) + "</b>";
	if (f.department) filt += " &nbsp;|&nbsp; Department: <b>" + e(f.department) + "</b>";
	if (f.branch) filt += " &nbsp;|&nbsp; Branch: <b>" + e(f.branch) + "</b>";
	if (f.employee) filt += " &nbsp;|&nbsp; Employee: <b>" + e(f.employee) + "</b>";
	const people = new Set(rows.map((r) => r.employee)).size;

	const body = rows.map((r, i) => `
		<tr>
			<td class="c">${i + 1}</td>
			<td>${e(d(r.attendance_date))}</td>
			<td>${e(r.employee)}</td>
			<td>${e(r.employee_name)}</td>
			<td>${e(r.department)}</td>
			<td>${e(r.shift)}</td>
			<td class="c b">${e(r.first_in)}</td>
			<td class="c b">${e(r.last_out)}</td>
			<td class="c">${e(r.hours)}</td>
			<td class="c">${e(r.punches)}</td>
			<td class="c red">Absent</td>
		</tr>`).join("");

	const html = `<!doctype html><html><head><meta charset="utf-8"><title>Attendance Audit Report</title>
	<style>
		@page { size: A4 landscape; margin: 10mm; }
		* { box-sizing: border-box; }
		body { font-family: Arial, Helvetica, sans-serif; color: #111; font-size: 12px; margin: 0;
			-webkit-print-color-adjust: exact; print-color-adjust: exact; }
		.head { display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #16233A; padding-bottom: 6px; margin-bottom: 8px; }
		.head img { height: 46px; }
		.title { text-align: right; }
		.title h2 { margin: 0; font-size: 18px; letter-spacing: 1px; color: #16233A; }
		.title div { font-size: 12px; margin-top: 3px; }
		.note { font-size: 11.5px; margin: 0 0 8px; color: #444; }
		table { width: 100%; border-collapse: collapse; }
		thead { display: table-header-group; }
		tr { page-break-inside: avoid; }
		th { background: #e9ecef; color: #111; text-align: left; padding: 6px; font-size: 12px; border: 1px solid #999; }
		td { padding: 5px 6px; border: 1px solid #bbb; vertical-align: top; }
		tbody tr:nth-child(even) td { background: #f7f8fa; }
		.c { text-align: center; } th.c { text-align: center; }
		.b { font-weight: bold; } .red { color: #c0332b; font-weight: bold; }
		.foot { display: flex; justify-content: space-between; margin-top: 10px; }
		.sign { margin-top: 45px; display: flex; justify-content: space-between; }
		.sign div { width: 30%; border-top: 1px solid #111; text-align: center; padding-top: 3px; }
	</style></head><body>
		<div class="head">
			<img src="${base}/files/atslogo.png" onerror="if(!this.dataset.t){this.dataset.t=1;this.src='${base}/files/ats.jpeg';}else{this.style.display='none';}">
			<div class="title"><h2>ATTENDANCE AUDIT REPORT</h2><div>${filt}</div></div>
		</div>
		<p class="note">Employees marked <b>Absent</b> although both check-in and check-out are recorded on the machine for that day.</p>
		<table>
			<thead><tr>
				<th class="c" style="width:4%">#</th>
				<th style="width:9%">Date</th>
				<th style="width:8%">Employee</th>
				<th style="width:20%">Employee Name</th>
				<th style="width:14%">Department</th>
				<th style="width:10%">Shift</th>
				<th class="c" style="width:7%">First IN</th>
				<th class="c" style="width:7%">Last OUT</th>
				<th class="c" style="width:7%">Hours</th>
				<th class="c" style="width:6%">Punches</th>
				<th class="c" style="width:8%">Attendance</th>
			</tr></thead>
			<tbody>${body}</tbody>
		</table>
		<div class="foot">
			<span>Records: <b>${rows.length}</b> &nbsp;|&nbsp; Employees: <b>${people}</b></span>
			<span>Printed on ${e(frappe.datetime.str_to_user(frappe.datetime.now_datetime()))}</span>
		</div>
		<div class="sign"><div>Prepared By</div><div>HR Manager</div><div>Approved By</div></div>
	</body></html>`;

	const old = document.getElementById("attendance-audit-print-frame");
	if (old) old.remove();
	const frame = document.createElement("iframe");
	frame.id = "attendance-audit-print-frame";
	frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;";
	document.body.appendChild(frame);
	const doc = frame.contentWindow.document;
	doc.open();
	doc.write(html);
	doc.close();
	setTimeout(() => { frame.contentWindow.focus(); frame.contentWindow.print(); }, 1200);
}