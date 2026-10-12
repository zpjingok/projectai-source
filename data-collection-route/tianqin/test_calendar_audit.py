import unittest
from copy import deepcopy

from calendar_audit import audit_rows


def bar(stamp, serial_id=None, **extra):
    row = {
        "time": stamp,
        "open": 10,
        "high": 12,
        "low": 9,
        "close": 11,
        "volume": 100,
        "open_interest": 500,
        "is_complete": True,
    }
    if serial_id is not None:
        row["serial_id"] = serial_id
    row.update(extra)
    return row


def calendar(start, end, closed=()):
    from datetime import date, timedelta

    first, last = date.fromisoformat(start), date.fromisoformat(end)
    closed = set(closed)
    dates = []
    cursor = first
    while cursor <= last:
        dates.append({"date": cursor.isoformat(), "trading": cursor.isoformat() not in closed})
        cursor += timedelta(days=1)
    return {"source": "TqSdk.get_trading_calendar", "dates": dates,
            "start": start, "end": end}


META = {"symbol": "KQ.i@DCE.p", "trading_time": {
    "day": [["09:00:00", "10:15:00"], ["10:30:00", "11:30:00"],
            ["13:30:00", "15:00:00"]],
    "night": [["21:00:00", "23:00:00"]],
}}


class CalendarAuditTests(unittest.TestCase):
    def test_friday_night_maps_to_monday_open_day(self):
        rows = [bar("2026-09-11T21:00:00+08:00", 1)]
        result = audit_rows(rows, 3600, calendar("2026-09-11", "2026-09-14",
                                                 closed=("2026-09-12", "2026-09-13")),
                            META, now="2026-09-11T21:30:00+08:00")
        self.assertEqual(result["rows"][0]["trading_date"], "2026-09-14")
        self.assertEqual(result["rows"][0]["calendar_status"], "open")

    def test_holiday_eve_and_missing_calendar_are_not_assumed_open(self):
        rows = [bar("2026-10-01T21:00:00+08:00", 7)]
        holiday = audit_rows(rows, 3600,
                             calendar("2026-10-01", "2026-10-06", closed=(
                                 "2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05")),
                             META, now="2026-10-01T21:30:00+08:00")
        self.assertIsNone(holiday["rows"][0]["trading_date"])
        self.assertEqual(holiday["rows"][0]["calendar_status"], "known_calendar_closed")
        self.assertEqual(holiday["status"], "fail")

        absent = audit_rows(rows, 3600, calendar_payload=None, quote_meta=META,
                            now="2026-10-01T21:30:00+08:00")
        self.assertIsNone(absent["rows"][0]["trading_date"])
        self.assertIn(absent["rows"][0]["calendar_status"], {"unknown_calendar", "unknown_sessions"})
        self.assertEqual(absent["status"], "unknown")

    def test_daily_timestamp_is_a_trading_date_label(self):
        result = audit_rows([bar("2026-09-11T00:00:00+08:00", 1)], 86400,
                            calendar("2026-09-10", "2026-09-12",
                                     closed=("2026-09-12",)), now="2026-09-11T15:00:00+08:00")
        self.assertEqual(result["rows"][0]["trading_date"], "2026-09-11")
        self.assertEqual(result["rows"][0]["calendar_status"], "open")

    def test_missing_daily_open_date_is_reported_only_inside_observed_bounds(self):
        payload = calendar("2026-09-10", "2026-09-14", closed=(
            "2026-09-12", "2026-09-13", "2026-09-14"))
        result = audit_rows([bar("2026-09-10T00:00:00+08:00", 10),
                             bar("2026-09-14T00:00:00+08:00", 11)], 86400,
                            payload, now="2026-09-14T15:00:00+08:00")
        self.assertEqual(result["counts"]["missing_daily_dates"], 1)
        self.assertEqual(result["rows"][1]["gap_before"], 1)
        self.assertEqual(result["rows"][1]["gap_status"], "missing_daily_dates")

    def test_serial_id_gap_is_not_inferred_across_a_row_without_id(self):
        result = audit_rows([bar("2026-09-10T09:00:00+08:00", 10),
                             bar("2026-09-10T09:01:00+08:00"),
                             bar("2026-09-10T09:02:00+08:00", 12)], 60,
                            calendar("2026-09-10", "2026-09-10"), META,
                            now="2026-09-10T09:03:00+08:00")
        self.assertEqual(result["counts"]["missing_serial_ids"], 0)
        self.assertIsNone(result["rows"][2]["gap_before"])

    def test_120_and_240_minute_buckets_can_start_at_0800(self):
        cal = calendar("2026-09-10", "2026-09-10")
        for seconds in (7200, 14400):
            with self.subTest(seconds=seconds):
                result = audit_rows([bar("2026-09-10T08:00:00+08:00", 1)], seconds,
                                    cal, META, now="2026-09-10T09:10:00+08:00")
                self.assertEqual(result["rows"][0]["trading_date"], "2026-09-10")
                self.assertNotEqual(result["rows"][0]["calendar_status"], "known_calendar_closed")

    def test_serial_id_jump_is_exact_review_evidence(self):
        result = audit_rows([bar("2026-09-10T09:00:00+08:00", 100),
                             bar("2026-09-10T09:02:00+08:00", 104)], 60,
                            calendar("2026-09-10", "2026-09-10"), META,
                            now="2026-09-10T09:03:00+08:00")
        self.assertEqual(result["counts"]["missing_serial_ids"], 3)
        item = next(i for i in result["issues"] if i["code"] == "missing_serial_ids")
        self.assertEqual(item["ranges"], [[101, 103]])
        self.assertEqual(item["severity"], "review")

    def test_duplicate_and_out_of_order_rows_fail(self):
        result = audit_rows([bar("2026-09-10T09:02:00+08:00", 2),
                             bar("2026-09-10T09:02:00+08:00", 3),
                             bar("2026-09-10T09:01:00+08:00", 4)], 60,
                            calendar("2026-09-10", "2026-09-10"), META,
                            now="2026-09-10T09:03:00+08:00")
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["counts"]["duplicate_times"], 1)
        self.assertEqual(result["counts"]["out_of_order_rows"], 1)

    def test_historical_session_template_does_not_confirm_old_gaps(self):
        result = audit_rows([bar("2021-03-08T08:00:00+08:00", 1),
                             bar("2021-03-08T12:00:00+08:00", 2)], 14400,
                            calendar("2021-03-08", "2021-03-08"), META,
                            now="2026-09-23T12:00:00+08:00")
        self.assertEqual(result["rows"][1]["gap_before"], 0)
        self.assertEqual(result["rows"][1]["continuity_status"], "continuous_by_serial_id")
        self.assertEqual(result["rows"][1]["session_status"], "unknown_historical_template")
        self.assertEqual(result["counts"]["time_gaps"], 0)
        self.assertEqual(result["scope"]["sessions"]["historical_validity"], "not_established")

    def test_calendar_lookup_stops_at_an_uncovered_day(self):
        incomplete = {"source": "Shinny public holiday", "start": "2026-09-11",
                      "end": "2026-09-14", "dates": [
                          {"date": "2026-09-11", "trading": True},
                          # 12th is intentionally absent, not assumed closed.
                          {"date": "2026-09-13", "trading": False},
                          {"date": "2026-09-14", "trading": True},
                      ]}
        result = audit_rows([bar("2026-09-11T21:00:00+08:00", 1)], 3600,
                            incomplete, META, now="2026-09-11T21:30:00+08:00")
        self.assertIsNone(result["rows"][0]["trading_date"])
        self.assertEqual(result["counts"]["calendar_coverage_gaps"], 1)
        self.assertEqual(result["scope"]["calendar"]["coverage_gap_dates"], ["2026-09-12"])

    def test_clock_distance_alone_does_not_populate_gap_before(self):
        result = audit_rows([bar("2026-09-10T09:00:00+08:00"),
                             bar("2026-09-10T13:00:00+08:00")], 3600,
                            calendar("2026-09-10", "2026-09-10"), META,
                            now="2026-09-10T13:00:00+08:00")
        self.assertIsNone(result["rows"][1]["gap_before"])
        self.assertEqual(result["rows"][1]["continuity_status"],
                         "time_delta_not_proof_of_missing_bar")

    def test_sdk_25_and_2630_clocks_cross_midnight_and_nested_index_metadata(self):
        sdk_index = {"index_metadata": {
            "instrument_id": "KQ.i@INE.sc",
            "trading_time": {"day": [["09:00:00", "10:15:00"]],
                             "night": [["21:00:00", "26:30:00"]]},
        }, "current_listed_contracts": {}}
        result = audit_rows([bar("2026-09-12T01:00:00+08:00", 11)], 3600,
                            calendar("2026-09-11", "2026-09-14",
                                     closed=("2026-09-12", "2026-09-13")),
                            sdk_index, now="2026-09-11T21:30:00+08:00")
        self.assertEqual(result["rows"][0]["trading_date"], "2026-09-14")
        self.assertEqual(result["scope"]["sessions"]["source"],
                         "symbols.index_metadata.trading_time")
        self.assertEqual(result["scope"]["sessions"]["symbol"], "KQ.i@INE.sc")
        self.assertEqual(result["scope"]["sessions"]["historical_validity"], "not_established")

        # The SDK clock permits 25:00 as well as 26:30.
        one_am = {"symbol": "KQ.i@SHFE.ni", "trading_time": {
            "night": [["21:00:00", "25:00:00"]]}}
        after_midnight = audit_rows([bar("2026-09-12T00:30:00+08:00", 12)], 1800,
                                    calendar("2026-09-11", "2026-09-14",
                                             closed=("2026-09-12", "2026-09-13")),
                                    one_am, now="2026-09-11T21:30:00+08:00")
        self.assertEqual(after_midnight["rows"][0]["trading_date"], "2026-09-14")

    def test_current_listed_contract_schedule_is_labeled_as_template_only(self):
        payload = {"symbol": "KQ.i@test", "index_metadata": {"instrument_id": "KQ.i@test"},
                   "current_listed_contracts": {
                       "sc2610": {"trading_time": {"night": [["21:00:00", "26:30:00"]]}},
                       "sc2612": {"trading_time": {"night": [["21:00:00", "26:30:00"]]}},
                   }}
        result = audit_rows([bar("2026-09-11T21:00:00+08:00", 1)], 3600,
                            calendar("2026-09-11", "2026-09-14",
                                     closed=("2026-09-12", "2026-09-13")), payload,
                            now="2026-09-11T21:30:00+08:00")
        self.assertEqual(result["scope"]["sessions"]["source"],
                         "current_listed_contracts.session_template")
        self.assertEqual(result["scope"]["sessions"]["template_symbol"], "sc2610")
        self.assertEqual(result["scope"]["sessions"]["historical_validity"], "not_established")

    def test_calendar_coverage_gap_is_counted_and_unknown(self):
        partial = {"source": "Shinny public holiday", "start": "2026-09-10",
                   "end": "2026-09-12", "dates": [
                       {"date": "2026-09-10", "trading": True},
                       {"date": "2026-09-12", "trading": True},
                   ]}
        result = audit_rows([bar("2026-09-10T00:00:00+08:00", 1),
                             bar("2026-09-12T00:00:00+08:00", 2)], 86400,
                            partial, now="2026-09-12T15:00:00+08:00")
        self.assertEqual(result["counts"]["calendar_coverage_gaps"], 1)
        self.assertEqual(result["scope"]["calendar"]["coverage_gap_dates"], ["2026-09-11"])
        self.assertEqual(result["scope"]["calendar"]["source"], "Shinny public holiday")

    def test_input_rows_are_copied_and_no_cost_or_pnl_is_added(self):
        source = [bar("2026-09-10T09:00:00+08:00", 1)]
        before = deepcopy(source)
        result = audit_rows(source, 60, calendar("2026-09-10", "2026-09-10"), META,
                            now="2026-09-10T09:01:00+08:00")
        self.assertEqual(source, before)
        self.assertIsNot(source[0], result["rows"][0])
        self.assertFalse({"cost", "pnl", "profit"} & result["rows"][0].keys())


if __name__ == "__main__":
    unittest.main(verbosity=2)
