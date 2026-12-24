# Copyright (c) 2026, Globcom Qatar and contributors
# License: MIT
"""Payroll Period Attendance Sheet.

One row per employee for a payroll period (ITAG KSA: inclusive 24th to 23rd),
with one column per day, per-employee summary totals, exception flags
(unmarked working days, Absent with punches, Present with 0 hours) and an
estimated overtime figure calculated from raw Employee Checkin punches.

All calculation lives in pure functions (no Frappe imports) so it can be unit
tested offline. `execute` only validates filters and reads from the database.
"""

import datetime
from collections import defaultdict

REPORT_NAME = "Payroll Period Attendance Sheet"
MAX_RANGE_DAYS = 62
CUTOFF_START_DAY = 24
CUTOFF_END_DAY = 23
# Until this day of the month the default period is the one that ended on the 23rd.
DEFAULT_PERIOD_SWITCH_DAY = 25

STANDARD_DAILY_HOURS = 8.0
MIN_OVERTIME_HOURS = 0.5
FACTORY_HOLIDAY_LIST_KEYWORD = "factory"
# Punches before 05:00 are treated as the previous day's after-midnight OUT and
# are ignored for overtime only (Absent-with-punches detection still counts them).
OVERTIME_DAY_START = datetime.time(5, 0)

CODE_PRESENT = "P"
CODE_PRESENT_ZERO = "P0"
CODE_ABSENT = "A"
CODE_ABSENT_PUNCHES = "A*"
CODE_LEAVE = "L"
CODE_HALF_DAY = "HD"
CODE_WFH = "WFH"
CODE_HOLIDAY = "H"
CODE_UNMARKED = "-"
CODE_NOT_APPLICABLE = ""


class ReportFilterError(ValueError):
	"""Raised for invalid report filters; `execute` turns it into frappe.throw."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def to_date(value):
	if value in (None, ""):
		return None
	if isinstance(value, datetime.datetime):
		return value.date()
	if isinstance(value, datetime.date):
		return value
	return datetime.date.fromisoformat(str(value)[:10])


def to_datetime(value):
	if isinstance(value, datetime.datetime):
		return value
	if isinstance(value, datetime.date):
		return datetime.datetime.combine(value, datetime.time())
	text = str(value).strip().replace("T", " ")
	if "." in text:
		text = text.split(".", 1)[0]
	if len(text) == 10:
		text += " 00:00:00"
	return datetime.datetime.fromisoformat(text)


def _flt(value):
	try:
		return float(value or 0)
	except (TypeError, ValueError):
		return 0.0


def _cint(value, default=0):
	"""Checkbox value: 1 only for 1 / True / "1"."""
	if value in (None, ""):
		return default
	if isinstance(value, str):
		return 1 if value.strip().lower() in ("1", "true", "yes") else 0
	try:
		return 1 if int(value) == 1 else 0
	except (TypeError, ValueError):
		return 0


def _is_submitted(row):
	try:
		return int(row.get("docstatus", 1)) == 1
	except (TypeError, ValueError):
		return False


def _add_months(year, month, delta):
	index = year * 12 + (month - 1) + delta
	return index // 12, index % 12 + 1


def date_range(from_date, to_date_):
	days = (to_date_ - from_date).days
	return [from_date + datetime.timedelta(days=i) for i in range(days + 1)]


def day_fieldname(day):
	return "d_" + day.strftime("%Y_%m_%d")


def day_label(day):
	return f"{day.day} {day.strftime('%b')}"


# ---------------------------------------------------------------------------
# Defaults and validation
# ---------------------------------------------------------------------------


def default_payroll_period(today):
	"""Inclusive 24th-23rd payroll period for the given date.

	Day of month <= 25 -> period started on the 24th of the previous month
	(e.g. 24 Dec 2026 -> 24 Nov 2026 .. 23 Dec 2026). Otherwise the period
	started on the 24th of the current month (e.g. 28 Dec 2026 ->
	24 Dec 2026 .. 23 Jan 2027).
	"""
	today = to_date(today)
	if today.day <= DEFAULT_PERIOD_SWITCH_DAY:
		year, month = _add_months(today.year, today.month, -1)
	else:
		year, month = today.year, today.month
	start = datetime.date(year, month, CUTOFF_START_DAY)
	end_year, end_month = _add_months(year, month, 1)
	end = datetime.date(end_year, end_month, CUTOFF_END_DAY)
	return start, end


def validate_filters(filters):
	filters = dict(filters or {})
	if not filters.get("from_date") or not filters.get("to_date"):
		raise ReportFilterError("Please set From Date and To Date.")
	try:
		from_date = to_date(filters["from_date"])
		to_date_ = to_date(filters["to_date"])
	except ValueError:
		raise ReportFilterError("From Date and To Date must be valid dates.")
	if from_date > to_date_:
		raise ReportFilterError("From Date cannot be after To Date.")
	days = (to_date_ - from_date).days + 1
	if days > MAX_RANGE_DAYS:
		raise ReportFilterError(
			f"The date range is {days} days. Please choose a range of {MAX_RANGE_DAYS} days or fewer."
		)
	filters["from_date"] = from_date
	filters["to_date"] = to_date_
	return filters


# ---------------------------------------------------------------------------
# Columns
# ---------------------------------------------------------------------------


def get_columns(days):
	columns = [
		{"label": "Employee", "fieldname": "employee", "fieldtype": "Link", "options": "Employee", "width": 120},
		{"label": "Employee Name", "fieldname": "employee_name", "fieldtype": "Data", "width": 170},
		{"label": "Department", "fieldname": "department", "fieldtype": "Link", "options": "Department", "width": 150},
		{"label": "Default Shift", "fieldname": "default_shift", "fieldtype": "Link", "options": "Shift Type", "width": 100},
		{"label": "Holiday List", "fieldname": "holiday_list", "fieldtype": "Link", "options": "Holiday List", "width": 150},
	]
	for day in days:
		columns.append(
			{"label": day_label(day), "fieldname": day_fieldname(day), "fieldtype": "Data", "width": 58}
		)
	columns += [
		{"label": "Present", "fieldname": "total_present", "fieldtype": "Float", "precision": 1, "width": 80},
		{"label": "Absent", "fieldname": "total_absent", "fieldtype": "Float", "precision": 1, "width": 80},
		{"label": "Leaves", "fieldname": "total_leaves", "fieldtype": "Float", "precision": 1, "width": 80},
		{"label": "Half Days", "fieldname": "total_half_days", "fieldtype": "Float", "precision": 1, "width": 85},
		{"label": "Holidays", "fieldname": "total_holidays", "fieldtype": "Int", "width": 80},
		{"label": "Unmarked", "fieldname": "unmarked_days", "fieldtype": "Int", "width": 85},
		{"label": "Absent w/ Punches", "fieldname": "absent_with_punches", "fieldtype": "Int", "width": 130},
		{"label": "Present 0 Hrs", "fieldname": "present_zero_hours", "fieldtype": "Int", "width": 110},
		{"label": "Working Hours", "fieldname": "total_working_hours", "fieldtype": "Float", "precision": 2, "width": 110},
		{"label": "Est. Overtime Hrs", "fieldname": "est_overtime_hrs", "fieldtype": "Float", "precision": 2, "width": 125},
	]
	return columns


# ---------------------------------------------------------------------------
# Pure report logic
# ---------------------------------------------------------------------------


def is_factory_employee(holiday_list):
	return FACTORY_HOLIDAY_LIST_KEYWORD in (holiday_list or "").lower()


def _attendance_code(status, working_hours, punch_count):
	if status == "Present":
		return CODE_PRESENT if _flt(working_hours) > 0 else CODE_PRESENT_ZERO
	if status == "Absent":
		return CODE_ABSENT_PUNCHES if punch_count else CODE_ABSENT
	if status == "On Leave":
		return CODE_LEAVE
	if status == "Half Day":
		return CODE_HALF_DAY
	if status == "Work From Home":
		return CODE_WFH
	return status or CODE_UNMARKED


def estimate_day_overtime(punches):
	"""Overtime hours for one employee-day from raw punches (first to last).

	Punches before 05:00 are ignored so a previous day's after-midnight OUT
	punch does not inflate this day's span.
	"""
	punches = [p for p in punches if p.time() >= OVERTIME_DAY_START]
	if len(punches) < 2:
		return 0.0
	span = (max(punches) - min(punches)).total_seconds() / 3600.0
	extra = span - STANDARD_DAILY_HOURS
	if span > STANDARD_DAILY_HOURS and extra >= MIN_OVERTIME_HOURS - 1e-9:
		return round(extra, 2)
	return 0.0


def _group_checkins(checkins):
	grouped = defaultdict(list)
	for c in checkins or []:
		if not c.get("employee") or not c.get("time"):
			continue
		stamp = to_datetime(c["time"])
		grouped[(c["employee"], stamp.date())].append(stamp)
	return grouped


def _group_attendance(attendance):
	grouped = {}
	for a in attendance or []:
		if not _is_submitted(a):
			continue
		key = (a.get("employee"), to_date(a.get("attendance_date")))
		grouped.setdefault(key, a)
	return grouped


def _group_holidays(holidays):
	grouped = defaultdict(set)
	for h in holidays or []:
		parent = h.get("parent") or h.get("holiday_list")
		if parent and h.get("holiday_date"):
			grouped[parent].add(to_date(h["holiday_date"]))
	return grouped


def select_employees(employees, attendance, filters):
	"""Active employees plus any employee with submitted Attendance in range."""
	with_attendance = {a.get("employee") for a in attendance or [] if _is_submitted(a)}
	selected = []
	for e in employees or []:
		name = e.get("name")
		if e.get("status") != "Active" and name not in with_attendance:
			continue
		if filters.get("company") and e.get("company") and e.get("company") != filters["company"]:
			continue
		if filters.get("department") and e.get("department") != filters["department"]:
			continue
		if filters.get("employee") and name != filters["employee"]:
			continue
		if filters.get("shift"):
			shifts = {e.get("default_shift")}
			shifts |= {a.get("shift") for a in attendance or [] if a.get("employee") == name}
			if filters["shift"] not in shifts:
				continue
		selected.append(e)
	return sorted(selected, key=lambda e: e.get("name") or "")


def build_report_data(
	employees,
	attendance,
	checkins,
	holidays,
	filters,
	as_of_date=None,
	company_default_holiday_list=None,
):
	"""Build (columns, rows) from plain lists of dicts.

	employees: Employee rows (name, employee_name, status, company, department,
		default_shift, holiday_list, date_of_joining, relieving_date)
	attendance: Attendance rows (employee, attendance_date, status, working_hours, docstatus, shift)
	checkins: Employee Checkin rows (employee, time)
	holidays: Holiday child rows (parent = Holiday List, holiday_date)
	"""
	filters = validate_filters(filters)
	from_date = filters["from_date"]
	to_date_ = filters["to_date"]
	as_of = to_date(as_of_date) or datetime.date.today()
	exceptions_only = _cint(filters.get("exceptions_only"), 0)
	factory_only = _cint(filters.get("overtime_factory_only"), 1)

	days = date_range(from_date, to_date_)
	att_map = _group_attendance(attendance)
	punch_map = _group_checkins(checkins)
	holiday_map = _group_holidays(holidays)

	rows = []
	for emp in select_employees(employees, attendance, filters):
		name = emp.get("name")
		holiday_list = emp.get("holiday_list") or company_default_holiday_list
		emp_holidays = holiday_map.get(holiday_list, set()) if holiday_list else set()
		joining = to_date(emp.get("date_of_joining"))
		relieving = to_date(emp.get("relieving_date"))
		count_overtime = (not factory_only) or is_factory_employee(holiday_list)

		row = {
			"employee": name,
			"employee_name": emp.get("employee_name"),
			"department": emp.get("department"),
			"default_shift": emp.get("default_shift"),
			"holiday_list": holiday_list,
		}
		present = absent = leaves = half_days = 0.0
		holidays_count = unmarked = absent_punches = present_zero = 0
		working_hours = overtime = 0.0

		for day in days:
			punches = punch_map.get((name, day), [])
			att = att_map.get((name, day))
			if att:
				code = _attendance_code(att.get("status"), att.get("working_hours"), len(punches))
				working_hours += _flt(att.get("working_hours"))
			elif day in emp_holidays:
				code = CODE_HOLIDAY
			elif (joining and day < joining) or (relieving and day > relieving):
				code = CODE_NOT_APPLICABLE
			elif day > as_of:
				code = CODE_NOT_APPLICABLE
			else:
				code = CODE_UNMARKED

			if code in (CODE_PRESENT, CODE_PRESENT_ZERO, CODE_WFH):
				present += 1
			elif code in (CODE_ABSENT, CODE_ABSENT_PUNCHES):
				absent += 1
			elif code == CODE_LEAVE:
				leaves += 1
			elif code == CODE_HALF_DAY:
				half_days += 1
				present += 0.5
				absent += 0.5
			elif code == CODE_HOLIDAY:
				holidays_count += 1
			elif code == CODE_UNMARKED:
				unmarked += 1
			if code == CODE_ABSENT_PUNCHES:
				absent_punches += 1
			if code == CODE_PRESENT_ZERO:
				present_zero += 1

			if count_overtime:
				overtime += estimate_day_overtime(punches)

			row[day_fieldname(day)] = code

		row.update(
			{
				"total_present": present,
				"total_absent": absent,
				"total_leaves": leaves,
				"total_half_days": half_days,
				"total_holidays": holidays_count,
				"unmarked_days": unmarked,
				"absent_with_punches": absent_punches,
				"present_zero_hours": present_zero,
				"total_working_hours": round(working_hours, 2),
				"est_overtime_hrs": round(overtime, 2),
			}
		)
		if exceptions_only and not (unmarked or absent_punches or present_zero):
			continue
		rows.append(row)

	return get_columns(days), rows


def get_report_summary(rows):
	def total(field):
		return sum(_flt(r.get(field)) for r in rows)

	return [
		{"label": "Total Employees", "value": len(rows), "datatype": "Int"},
		{"label": "Total Present Days", "value": total("total_present"), "datatype": "Float"},
		{"label": "Total Absent Days", "value": total("total_absent"), "datatype": "Float"},
		{"label": "Unmarked Working Days", "value": int(total("unmarked_days")), "datatype": "Int", "indicator": "Orange"},
		{"label": "Absent with Punches", "value": int(total("absent_with_punches")), "datatype": "Int", "indicator": "Red"},
		{
			"label": "Total Est. Overtime Hrs",
			"value": round(total("est_overtime_hrs"), 2),
			"datatype": "Float",
			"indicator": "Blue",
		},
	]


# ---------------------------------------------------------------------------
# Frappe entry point
# ---------------------------------------------------------------------------


def execute(filters=None):
	import frappe
	from frappe import _
	from frappe.utils import getdate, today

	try:
		filters = validate_filters(filters)
	except ReportFilterError as e:
		frappe.throw(_(str(e)), title=_("Invalid Filters"))

	from_date = filters["from_date"]
	to_date_ = filters["to_date"]

	attendance = frappe.get_all(
		"Attendance",
		filters={"docstatus": 1, "attendance_date": ["between", [from_date, to_date_]]},
		fields=["employee", "attendance_date", "status", "working_hours", "shift", "docstatus"],
	)

	employees = frappe.get_all(
		"Employee",
		fields=[
			"name",
			"employee_name",
			"status",
			"company",
			"department",
			"default_shift",
			"holiday_list",
			"date_of_joining",
			"relieving_date",
		],
	)

	checkins = frappe.get_all(
		"Employee Checkin",
		filters={
			"time": [
				"between",
				[
					datetime.datetime.combine(from_date, datetime.time.min),
					datetime.datetime.combine(to_date_, datetime.time.max),
				],
			]
		},
		fields=["employee", "time"],
	)

	company_default = None
	if filters.get("company"):
		company_default = frappe.db.get_value("Company", filters["company"], "default_holiday_list")

	holiday_lists = {e.get("holiday_list") for e in employees if e.get("holiday_list")}
	if company_default:
		holiday_lists.add(company_default)

	holidays = []
	if holiday_lists:
		holidays = frappe.get_all(
			"Holiday",
			filters={
				"parent": ["in", sorted(holiday_lists)],
				"parenttype": "Holiday List",
				"holiday_date": ["between", [from_date, to_date_]],
			},
			fields=["parent", "holiday_date"],
		)

	columns, rows = build_report_data(
		employees,
		attendance,
		checkins,
		holidays,
		filters,
		as_of_date=getdate(today()),
		company_default_holiday_list=company_default,
	)

	message = _(
		"P Present · P0 Present with 0 hours · A Absent · A* Absent with punches · L On Leave · "
		"HD Half Day · WFH Work From Home · H Holiday · - Unmarked working day. "
		"Est. Overtime Hrs is calculated from raw check-ins (last minus first punch, over 8 hours, 30-minute minimum, punches before 05:00 ignored) for review only."
	)
	return columns, rows, message, None, get_report_summary(rows)
