# Copyright (c) 2026, Globcom Qatar and contributors
# License: MIT
"""Offline unit tests for Payroll Period Attendance Sheet (no Frappe bench needed).

Run: python3 -m unittest erpcloud_itagksa.itag_ksa_hr.report.payroll_period_attendance_sheet.test_payroll_period_attendance_sheet
"""

import datetime
import unittest

from erpcloud_itagksa.itag_ksa_hr.report.payroll_period_attendance_sheet import (
	payroll_period_attendance_sheet as rpt,
)

D = datetime.date


def emp(name, **kw):
	row = {
		"name": name,
		"employee_name": f"Employee {name}",
		"status": "Active",
		"company": "ITAG",
		"department": "Operations - ITAG",
		"default_shift": "Morning",
		"holiday_list": "Holiday List Factory",
		"date_of_joining": "2020-01-01",
		"relieving_date": None,
	}
	row.update(kw)
	return row


def att(employee, date, status, hours=0, docstatus=1, shift="Morning"):
	return {
		"employee": employee,
		"attendance_date": date,
		"status": status,
		"working_hours": hours,
		"docstatus": docstatus,
		"shift": shift,
	}


def chk(employee, stamp):
	return {"employee": employee, "time": stamp}


def hol(parent, date):
	return {"parent": parent, "holiday_date": date}


def run(employees, attendance=(), checkins=(), holidays=(), as_of="2026-12-31", **filters):
	f = {"from_date": "2026-12-01", "to_date": "2026-12-07", "company": "ITAG"}
	f.update(filters)
	return rpt.build_report_data(list(employees), list(attendance), list(checkins), list(holidays), f, as_of_date=as_of)


def codes(row, start="2026-12-01", end="2026-12-07"):
	return [row[rpt.day_fieldname(d)] for d in rpt.date_range(D.fromisoformat(start), D.fromisoformat(end))]


class TestDefaultPeriod(unittest.TestCase):
	def test_24_dec_defaults_to_24_nov_23_dec(self):
		self.assertEqual(rpt.default_payroll_period("2026-12-24"), (D(2026, 11, 24), D(2026, 12, 23)))

	def test_25th_still_previous_period(self):
		self.assertEqual(rpt.default_payroll_period("2026-12-25"), (D(2026, 11, 24), D(2026, 12, 23)))

	def test_26th_starts_new_period(self):
		self.assertEqual(rpt.default_payroll_period("2026-12-26"), (D(2026, 12, 24), D(2027, 1, 23)))

	def test_year_boundary_january(self):
		self.assertEqual(rpt.default_payroll_period("2027-01-10"), (D(2026, 12, 24), D(2027, 1, 23)))

	def test_first_of_month(self):
		self.assertEqual(rpt.default_payroll_period("2026-03-01"), (D(2026, 2, 24), D(2026, 3, 23)))

	def test_leap_february(self):
		self.assertEqual(rpt.default_payroll_period("2028-03-05"), (D(2028, 2, 24), D(2028, 3, 23)))


class TestValidation(unittest.TestCase):
	def test_from_after_to(self):
		with self.assertRaises(rpt.ReportFilterError):
			rpt.validate_filters({"from_date": "2026-12-10", "to_date": "2026-12-01"})

	def test_missing_dates(self):
		with self.assertRaises(rpt.ReportFilterError):
			rpt.validate_filters({"from_date": "2026-12-10"})

	def test_62_days_allowed(self):
		f = rpt.validate_filters({"from_date": "2026-12-01", "to_date": "2027-01-31"})
		self.assertEqual((f["to_date"] - f["from_date"]).days + 1, 62)

	def test_63_days_rejected(self):
		with self.assertRaises(rpt.ReportFilterError) as ctx:
			rpt.validate_filters({"from_date": "2026-12-01", "to_date": "2027-02-01"})
		self.assertIn("62 days", str(ctx.exception))


class TestCellCodes(unittest.TestCase):
	def test_all_codes(self):
		# 1 Dec Tue .. 7 Dec Mon; 4 Dec Friday holiday, 5 Dec Saturday holiday (Admin)
		employees = [emp("E1", holiday_list="Holiday List Admin")]
		attendance = [
			att("E1", "2026-12-01", "Present", 8),
			att("E1", "2026-12-02", "Present", 0),
			att("E1", "2026-12-03", "Absent"),
			att("E1", "2026-12-06", "Absent"),
		]
		checkins = [chk("E1", "2026-12-03 07:40:00")]
		holidays = [hol("Holiday List Admin", "2026-12-04"), hol("Holiday List Admin", "2026-12-05")]
		_, rows = run(employees, attendance, checkins, holidays)
		# 6 Dec is a working day with no attendance -> unmarked
		self.assertEqual(codes(rows[0]), ["P", "P0", "A*", "H", "H", "A", "-"])

	def test_on_leave_code(self):
		_, rows = run([emp("E1")], [att("E1", "2026-12-01", "On Leave")])
		self.assertEqual(codes(rows[0])[0], "L")
		self.assertEqual(rows[0]["total_leaves"], 1)

	def test_half_day_and_wfh(self):
		attendance = [att("E1", "2026-12-01", "Half Day", 4), att("E1", "2026-12-02", "Work From Home", 8)]
		_, rows = run([emp("E1")], attendance)
		self.assertEqual(codes(rows[0])[:2], ["HD", "WFH"])
		self.assertEqual(rows[0]["total_half_days"], 1)
		self.assertEqual(rows[0]["total_present"], 1.5)
		self.assertEqual(rows[0]["total_absent"], 0.5)

	def test_cancelled_attendance_ignored(self):
		attendance = [att("E1", "2026-12-01", "Absent", docstatus=2), att("E1", "2026-12-01", "Present", 8)]
		_, rows = run([emp("E1")], attendance)
		self.assertEqual(codes(rows[0])[0], "P")

	def test_attendance_on_holiday_wins(self):
		_, rows = run(
			[emp("E1")],
			[att("E1", "2026-12-04", "Present", 6)],
			holidays=[hol("Holiday List Factory", "2026-12-04")],
		)
		self.assertEqual(codes(rows[0])[3], "P")

	def test_present_null_hours_is_p0(self):
		_, rows = run([emp("E1")], [att("E1", "2026-12-01", "Present", None)])
		self.assertEqual(codes(rows[0])[0], "P0")
		self.assertEqual(rows[0]["present_zero_hours"], 1)

	def test_before_joining_and_after_relieving_blank(self):
		employees = [
			emp("E1", date_of_joining="2026-12-03"),
			emp("E2", status="Left", relieving_date="2026-12-02"),
		]
		attendance = [att("E2", "2026-12-01", "Present", 8)]
		_, rows = run(employees, attendance)
		by = {r["employee"]: r for r in rows}
		self.assertEqual(codes(by["E1"])[:3], ["", "", "-"])
		self.assertEqual(codes(by["E2"])[:3], ["P", "-", ""])
		self.assertEqual(by["E2"]["unmarked_days"], 1)

	def test_future_dates_blank(self):
		_, rows = run([emp("E1")], [att("E1", "2026-12-01", "Present", 8)], as_of="2026-12-03")
		self.assertEqual(codes(rows[0]), ["P", "-", "-", "", "", "", ""])
		self.assertEqual(rows[0]["unmarked_days"], 2)

	def test_company_default_holiday_list_fallback(self):
		f = {"from_date": "2026-12-01", "to_date": "2026-12-07"}
		_, rows = rpt.build_report_data(
			[emp("E1", holiday_list=None)],
			[],
			[],
			[hol("Holiday List Admin", "2026-12-04")],
			f,
			as_of_date="2026-12-31",
			company_default_holiday_list="Holiday List Admin",
		)
		self.assertEqual(codes(rows[0])[3], "H")
		self.assertEqual(rows[0]["holiday_list"], "Holiday List Admin")


class TestEmployeesAndFilters(unittest.TestCase):
	def test_left_employee_with_attendance_included_inactive_without_excluded(self):
		employees = [emp("E1"), emp("E2", status="Left"), emp("E3", status="Inactive"), emp("E4", status="Left")]
		_, rows = run(employees, [att("E2", "2026-12-01", "Absent")])
		self.assertEqual([r["employee"] for r in rows], ["E1", "E2"])

	def test_department_employee_company_filters(self):
		employees = [emp("E1"), emp("E2", department="Sales - ITAG"), emp("E3", company="Other")]
		_, rows = run(employees, department="Operations - ITAG")
		self.assertEqual([r["employee"] for r in rows], ["E1"])
		_, rows = run(employees, employee="E2")
		self.assertEqual([r["employee"] for r in rows], ["E2"])

	def test_shift_filter_matches_default_or_attendance_shift(self):
		employees = [emp("E1"), emp("E2", default_shift="Evening"), emp("E3", default_shift=None)]
		_, rows = run(employees, [att("E3", "2026-12-01", "Present", 8, shift="Evening")], shift="Evening")
		self.assertEqual([r["employee"] for r in rows], ["E2", "E3"])

	def test_exceptions_only(self):
		employees = [emp("E1"), emp("E2"), emp("E3"), emp("E4")]
		all_days = [f"2026-12-0{i}" for i in range(1, 8)]
		attendance = [att("E1", d, "Present", 8) for d in all_days]
		attendance += [att("E2", d, "Present", 8) for d in all_days[:-1]]  # E2 unmarked on 7 Dec
		attendance += [att("E3", d, "Present", 8) for d in all_days]
		attendance[len(attendance) - 1] = att("E3", "2026-12-07", "Present", 0)
		attendance += [att("E4", d, "Present", 8) for d in all_days]
		attendance[-1] = att("E4", "2026-12-07", "Absent")
		checkins = [chk("E4", "2026-12-07 08:00:00")]
		_, rows = run(employees, attendance, checkins, exceptions_only=1)
		self.assertEqual([r["employee"] for r in rows], ["E2", "E3", "E4"])
		_, rows = run(employees, attendance, checkins, exceptions_only=0)
		self.assertEqual(len(rows), 4)


class TestOvertime(unittest.TestCase):
	def test_estimate_rules(self):
		dt = datetime.datetime
		p = lambda *ts: [dt.fromisoformat(t) for t in ts]
		self.assertEqual(rpt.estimate_day_overtime(p("2026-12-01 07:30:00")), 0.0)  # single punch
		self.assertEqual(rpt.estimate_day_overtime(p("2026-12-01 07:30:00", "2026-12-01 15:30:00")), 0.0)  # 8h
		self.assertEqual(rpt.estimate_day_overtime(p("2026-12-01 07:30:00", "2026-12-01 15:59:00")), 0.0)  # +29 min
		self.assertEqual(rpt.estimate_day_overtime(p("2026-12-01 07:30:00", "2026-12-01 16:00:00")), 0.5)  # +30 min
		self.assertEqual(
			rpt.estimate_day_overtime(
				p("2026-12-01 18:00:00", "2026-12-01 07:20:00", "2026-12-01 12:00:00")
			),
			2.67,
		)

	def test_pre_0500_punch_excluded_from_overtime(self):
		dt = datetime.datetime
		p = lambda *xs: [dt.fromisoformat(x) for x in xs]
		# 00:30 belongs to the previous day: span is 07:30-17:30 = 10h -> 2.0h OT, not 9.0h
		self.assertEqual(
			rpt.estimate_day_overtime(p("2026-12-02 00:30:00", "2026-12-02 07:30:00", "2026-12-02 17:30:00")),
			2.0,
		)
		# only one valid daytime punch -> no overtime
		self.assertEqual(rpt.estimate_day_overtime(p("2026-12-02 00:30:00", "2026-12-02 16:00:00")), 0.0)
		# 04:59 ignored, 05:00 kept
		self.assertEqual(rpt.estimate_day_overtime(p("2026-12-02 04:59:59", "2026-12-02 07:00:00", "2026-12-02 17:00:00")), 2.0)
		self.assertEqual(rpt.estimate_day_overtime(p("2026-12-02 05:00:00", "2026-12-02 17:00:00")), 4.0)

	def test_pre_0500_punch_still_flags_absent_with_punches(self):
		_, rows = run([emp("E1")], [att("E1", "2026-12-02", "Absent")], [chk("E1", "2026-12-02 00:30:00")])
		self.assertEqual(codes(rows[0])[1], "A*")
		self.assertEqual(rows[0]["absent_with_punches"], 1)
		self.assertEqual(rows[0]["est_overtime_hrs"], 0.0)

	def test_factory_only_default(self):
		employees = [emp("F1", holiday_list="Holiday List Factory"), emp("A1", holiday_list="Holiday List Admin")]
		checkins = []
		for e in ("F1", "A1"):
			checkins += [chk(e, "2026-12-01 07:00:00"), chk(e, "2026-12-01 17:30:00")]  # 10.5h -> 2.5
		_, rows = run(employees, checkins=checkins)
		by = {r["employee"]: r for r in rows}
		self.assertEqual(by["F1"]["est_overtime_hrs"], 2.5)
		self.assertEqual(by["A1"]["est_overtime_hrs"], 0.0)
		_, rows = run(employees, checkins=checkins, overtime_factory_only=0)
		by = {r["employee"]: r for r in rows}
		self.assertEqual(by["A1"]["est_overtime_hrs"], 2.5)

	def test_overtime_sums_across_days(self):
		checkins = [
			chk("F1", "2026-12-01 07:00:00"),
			chk("F1", "2026-12-01 17:00:00"),  # 10h -> 2
			chk("F1", "2026-12-02 07:00:00"),
			chk("F1", "2026-12-02 16:15:00"),  # 9.25h -> 1.25
		]
		_, rows = run([emp("F1")], checkins=checkins)
		self.assertEqual(rows[0]["est_overtime_hrs"], 3.25)


class TestColumnsAndSummary(unittest.TestCase):
	def test_columns_layout(self):
		columns, _ = run([emp("E1")])
		names = [c["fieldname"] for c in columns]
		self.assertEqual(names[:5], ["employee", "employee_name", "department", "default_shift", "holiday_list"])
		self.assertEqual(names[5:12], [f"d_2026_12_0{i}" for i in range(1, 8)])
		self.assertEqual(columns[5]["label"], "1 Dec")
		self.assertEqual(
			names[12:],
			[
				"total_present",
				"total_absent",
				"total_leaves",
				"total_half_days",
				"total_holidays",
				"unmarked_days",
				"absent_with_punches",
				"present_zero_hours",
				"total_working_hours",
				"est_overtime_hrs",
			],
		)

	def test_year_boundary_columns(self):
		columns, _ = run([emp("E1")], from_date="2026-12-24", to_date="2027-01-23")
		day_cols = [c for c in columns if c["fieldname"].startswith("d_")]
		self.assertEqual(len(day_cols), 31)
		self.assertEqual(day_cols[0]["label"], "24 Dec")
		self.assertEqual(day_cols[-1]["label"], "23 Jan")

	def test_report_summary(self):
		attendance = [att("E1", "2026-12-01", "Present", 8), att("E1", "2026-12-02", "Absent")]
		checkins = [chk("E1", "2026-12-02 09:00:00")]
		_, rows = run([emp("E1")], attendance, checkins)
		summary = {s["label"]: s["value"] for s in rpt.get_report_summary(rows)}
		self.assertEqual(summary["Total Employees"], 1)
		self.assertEqual(summary["Total Present Days"], 1)
		self.assertEqual(summary["Total Absent Days"], 1)
		self.assertEqual(summary["Absent with Punches"], 1)
		self.assertEqual(summary["Unmarked Working Days"], 5)


if __name__ == "__main__":
	unittest.main()
