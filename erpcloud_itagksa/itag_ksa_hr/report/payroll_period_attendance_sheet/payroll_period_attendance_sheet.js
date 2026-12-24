// Copyright (c) 2026, Globcom Qatar and contributors
// License: MIT

// Inclusive 24th-23rd payroll period. Up to the 25th of a month the default is
// the period that ended on the 23rd (e.g. 24 Dec -> 24 Nov to 23 Dec).
function payroll_period_defaults() {
	const now = moment(frappe.datetime.get_today());
	const start = now.date() <= 25 ? now.clone().subtract(1, "months").date(24) : now.clone().date(24);
	const end = start.clone().add(1, "months").date(23);
	return {
		from_date: start.format("YYYY-MM-DD"),
		to_date: end.format("YYYY-MM-DD"),
	};
}

const PAYROLL_ATTENDANCE_CODE_STYLES = {
	P: { color: "var(--green-600, #28a745)" },
	P0: { color: "var(--orange-600, #e67e22)", weight: 600 },
	A: { color: "var(--red-600, #e03636)" },
	"A*": { color: "var(--red-600, #e03636)", weight: 700 },
	L: { color: "var(--blue-600, #2490ef)" },
	HD: { color: "var(--orange-600, #e67e22)" },
	WFH: { color: "var(--green-600, #28a745)" },
	H: { color: "var(--gray-500, #8d99a6)" },
	"-": { color: "var(--yellow-600, #d9910b)", weight: 700 },
};

frappe.query_reports["Payroll Period Attendance Sheet"] = {
	filters: [
		{
			fieldname: "from_date",
			label: __("From Date"),
			fieldtype: "Date",
			reqd: 1,
			default: payroll_period_defaults().from_date,
		},
		{
			fieldname: "to_date",
			label: __("To Date"),
			fieldtype: "Date",
			reqd: 1,
			default: payroll_period_defaults().to_date,
		},
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			reqd: 1,
			default: frappe.defaults.get_user_default("Company"),
		},
		{
			fieldname: "department",
			label: __("Department"),
			fieldtype: "Link",
			options: "Department",
		},
		{
			fieldname: "shift",
			label: __("Shift"),
			fieldtype: "Link",
			options: "Shift Type",
		},
		{
			fieldname: "employee",
			label: __("Employee"),
			fieldtype: "Link",
			options: "Employee",
		},
		{
			fieldname: "exceptions_only",
			label: __("Exceptions Only"),
			fieldtype: "Check",
			default: 0,
		},
		{
			fieldname: "overtime_factory_only",
			label: __("Overtime for Factory Only"),
			fieldtype: "Check",
			default: 1,
		},
	],

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname && column.fieldname.startsWith("d_") && data) {
			const code = data[column.fieldname];
			const style = PAYROLL_ATTENDANCE_CODE_STYLES[code];
			if (style) {
				const weight = style.weight ? `font-weight:${style.weight};` : "";
				return `<span style="color:${style.color};${weight}" title="${frappe.utils.escape_html(
					payroll_attendance_code_title(code)
				)}">${frappe.utils.escape_html(code)}</span>`;
			}
		}
		if (data && column.fieldname === "unmarked_days" && data.unmarked_days > 0) {
			return `<span style="color:var(--yellow-600, #d9910b);font-weight:600">${value}</span>`;
		}
		if (data && column.fieldname === "absent_with_punches" && data.absent_with_punches > 0) {
			return `<span style="color:var(--red-600, #e03636);font-weight:700">${value}</span>`;
		}
		if (data && column.fieldname === "present_zero_hours" && data.present_zero_hours > 0) {
			return `<span style="color:var(--orange-600, #e67e22);font-weight:600">${value}</span>`;
		}
		return value;
	},
};

function payroll_attendance_code_title(code) {
	return (
		{
			P: __("Present"),
			P0: __("Present with 0 hours"),
			A: __("Absent"),
			"A*": __("Absent with punches"),
			L: __("On Leave"),
			HD: __("Half Day"),
			WFH: __("Work From Home"),
			H: __("Holiday"),
			"-": __("Unmarked working day"),
		}[code] || code
	);
}
