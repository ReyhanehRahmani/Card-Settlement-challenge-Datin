"""Unit tests for settlement.py (step 2) plus a smoke test for main.py.

Run from the project root:   bash test.sh
or directly:                 python3 -m unittest discover -s src -v

Only the standard library is used. The fee oracle below uses fractions.Fraction
(exact rational arithmetic) so it is independent of the integer formula in the
code under test.
"""
import calendar
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from settlement import (parse_instant, sort_txs, classify_versions,  # noqa: E402
                        compute_fee)

ROOT = os.path.dirname(HERE)
CASES = os.path.join(ROOT, "tests", "cases")
MAIN = os.path.join(HERE, "main.py")


def ref_instant(y, mo, d, h, mi, s, off_minutes=0):
    """Independent reference: calendar.timegm minus the offset."""
    return calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0)) - off_minutes * 60


def fee_oracle(amount, bps, r):
    """Exact amount*bps/10000, nearest multiple of r, exact halves go up."""
    exact = Fraction(amount * bps, 10000)
    return math.floor(exact / r + Fraction(1, 2)) * r


def mk(tx_id, at, type_="topup", account="A-1", amount=100, **extra):
    d = {"txId": tx_id, "type": type_, "accountId": account,
         "amount": amount, "at": at}
    d.update(extra)
    return d


def verdicts(txs):
    return [v for _, _, v in classify_versions(sort_txs(txs))]


# --------------------------------------------------------------------------
# compute_fee
# --------------------------------------------------------------------------
class ComputeFeeTests(unittest.TestCase):

    def test_table_from_the_task(self):
        # (feeBps, feeRounding, amount, expected fee) - section 5 of the task
        for bps, r, amount, want in [
            (150, 100, 150000, 2300),     # exact 2250, midpoint goes up
            (150, 100, 1236000, 18500),   # exact 18540
            (150, 100, 385000, 5800),     # exact 5775
            (99, 1, 10051, 100),          # exact 99.5049, truncating gives 99
        ]:
            with self.subTest(bps=bps, r=r, amount=amount):
                self.assertEqual(compute_fee(amount, bps, r), want)

    def test_midpoint_rounds_up_not_to_even(self):
        # Python's round() would give the even neighbour for each of these.
        for bps, r, amount, want in [
            (1000, 1, 25, 3),      # 2.5  -> 3 (round() gives 2)
            (1000, 1, 45, 5),      # 4.5  -> 5 (round() gives 4)
            (150, 1, 300, 5),      # 4.5  -> 5 (round() gives 4)
            (150, 100, 150000, 2300),
            (150, 100, 190000, 2900),   # exact 2850, 28.5 multiples -> 29
        ]:
            with self.subTest(bps=bps, r=r, amount=amount):
                self.assertEqual(compute_fee(amount, bps, r), want)

    def test_one_unit_either_side_of_midpoint(self):
        self.assertEqual(compute_fee(149999, 150, 100), 2200)  # just below
        self.assertEqual(compute_fee(150000, 150, 100), 2300)  # exactly half
        self.assertEqual(compute_fee(150001, 150, 100), 2300)  # just above

    def test_no_early_truncation(self):
        self.assertEqual(compute_fee(10049, 99, 1), 99)    # 99.4851
        self.assertEqual(compute_fee(10050, 99, 1), 99)    # 99.495
        self.assertEqual(compute_fee(10051, 99, 1), 100)   # 99.5049
        self.assertEqual(compute_fee(10101, 99, 1), 100)   # 100.0 exactly

    def test_fee_can_be_zero_for_small_amounts(self):
        self.assertEqual(compute_fee(1, 150, 100), 0)
        self.assertEqual(compute_fee(10, 150, 100), 0)
        self.assertEqual(compute_fee(49999, 1000, 10000), 0)   # 4999.9 < 5000
        self.assertEqual(compute_fee(50000, 1000, 10000), 10000)  # exactly half

    def test_zero_bps_is_always_zero(self):
        for r in (1, 7, 100, 10000):
            for amount in (1, 999, 10 ** 8):
                with self.subTest(r=r, amount=amount):
                    self.assertEqual(compute_fee(amount, 0, r), 0)

    def test_large_amounts_no_overflow(self):
        # 2 * amount * bps = 2e11 > 2**31, so a 32-bit int would break here
        self.assertEqual(compute_fee(10 ** 8, 1000, 10000), 10_000_000)
        self.assertEqual(compute_fee(99_999_999, 1000, 10000), 10_000_000)
        self.assertEqual(compute_fee(10 ** 8, 1000, 1), 10_000_000)
        self.assertEqual(compute_fee(10 ** 8, 1, 1), 10_000)

    def test_result_is_a_plain_int(self):
        for args in [(150000, 150, 100), (1, 150, 100), (5, 0, 100)]:
            self.assertIs(type(compute_fee(*args)), int)

    def test_rounding_unit_one_and_ten_thousand(self):
        self.assertEqual(compute_fee(12345, 777, 1), fee_oracle(12345, 777, 1))
        self.assertEqual(compute_fee(12345, 777, 10000),
                         fee_oracle(12345, 777, 10000))

    def test_matches_exact_oracle_exhaustively(self):
        for r in (1, 10, 100, 1000, 10000):
            for bps in (0, 1, 50, 99, 150, 333, 999, 1000):
                for amount in range(1, 2501):
                    got = compute_fee(amount, bps, r)
                    if got != fee_oracle(amount, bps, r):
                        self.fail("amount=%d bps=%d r=%d got=%d want=%d" % (
                            amount, bps, r, got, fee_oracle(amount, bps, r)))

    def test_matches_exact_oracle_on_random_large_inputs(self):
        rnd = random.Random(20260307)
        for _ in range(20000):
            amount = rnd.randint(1, 10 ** 8)
            bps = rnd.randint(0, 1000)
            r = rnd.choice([1, 2, 3, 5, 10, 50, 100, 250, 1000, 9999, 10000])
            self.assertEqual(compute_fee(amount, bps, r),
                             fee_oracle(amount, bps, r),
                             (amount, bps, r))

    def test_multiple_of_r_and_within_half_r_of_exact(self):
        rnd = random.Random(7)
        for _ in range(5000):
            amount = rnd.randint(1, 10 ** 7)
            bps = rnd.randint(1, 1000)
            r = rnd.choice([1, 10, 100, 10000])
            fee = compute_fee(amount, bps, r)
            self.assertEqual(fee % r, 0)
            self.assertLessEqual(abs(Fraction(fee) - Fraction(amount * bps, 10000)),
                                 Fraction(r, 2))

    def test_monotonic_in_amount(self):
        prev = 0
        for amount in range(1, 6001):
            fee = compute_fee(amount, 150, 100)
            self.assertGreaterEqual(fee, prev, amount)
            prev = fee


# --------------------------------------------------------------------------
# parse_instant
# --------------------------------------------------------------------------
class ParseInstantTests(unittest.TestCase):

    def test_epoch(self):
        self.assertEqual(parse_instant("1970-01-01T00:00:00Z"), 0)
        self.assertEqual(parse_instant("1970-01-01T00:00:01Z"), 1)
        self.assertEqual(parse_instant("1970-01-01T03:30:00+03:30"), 0)

    def test_matches_independent_reference(self):
        self.assertEqual(parse_instant("2026-03-01T08:30:00+03:30"),
                         ref_instant(2026, 3, 1, 8, 30, 0, 210))
        self.assertEqual(parse_instant("2026-04-02T05:30:00Z"),
                         ref_instant(2026, 4, 2, 5, 30, 0))
        self.assertEqual(parse_instant("2026-04-03T00:30:00-05:00"),
                         ref_instant(2026, 4, 3, 0, 30, 0, -300))

    def test_same_instant_in_different_offsets(self):
        same = ["2026-04-02T05:30:00Z",
                "2026-04-02T09:00:00+03:30",
                "2026-04-02T00:30:00-05:00",
                "2026-04-02T05:30:00+00:00",
                "2026-04-02T05:30:00-00:00",
                "2026-04-02T11:15:00+05:45",
                "2026-04-01T20:00:00-09:30",
                "2026-04-02T19:30:00+14:00",
                "2026-04-01T17:30:00-12:00"]
        self.assertEqual(len({parse_instant(a) for a in same}), 1)

    def test_one_second_differences(self):
        a = parse_instant("2026-04-02T09:00:00+03:30")
        self.assertEqual(parse_instant("2026-04-02T05:30:01Z") - a, 1)
        self.assertEqual(parse_instant("2026-04-02T05:29:59Z") - a, -1)

    def test_string_order_disagrees_with_instant_order(self):
        early = "2026-04-02T09:00:00+03:30"   # 05:30Z
        late = "2026-04-02T06:00:00Z"
        self.assertGreater(early, late)         # the raw strings
        self.assertLess(parse_instant(early), parse_instant(late))

    def test_date_changes_with_offset(self):
        # local date is 04-03 but the UTC date is still 04-02
        self.assertEqual(parse_instant("2026-04-03T01:00:00+03:30"),
                         ref_instant(2026, 4, 2, 21, 30, 0))
        self.assertEqual(parse_instant("2026-12-31T23:59:59-05:00"),
                         parse_instant("2027-01-01T04:59:59Z"))

    def test_before_epoch(self):
        self.assertEqual(parse_instant("1969-12-31T23:59:59Z"), -1)
        self.assertEqual(parse_instant("1969-12-31T23:59:59+01:00"), -3601)
        self.assertEqual(parse_instant("1960-01-01T00:00:00Z"),
                         ref_instant(1960, 1, 1, 0, 0, 0))

    def test_after_2038(self):
        self.assertEqual(parse_instant("2038-01-19T03:14:08Z"), 2 ** 31)
        self.assertEqual(parse_instant("2040-01-01T00:00:00Z"),
                         ref_instant(2040, 1, 1, 0, 0, 0))

    def test_leap_days(self):
        day = 86400
        p = parse_instant
        self.assertEqual(p("2028-03-01T00:00:00Z") - p("2028-02-29T00:00:00Z"), day)
        self.assertEqual(p("2028-02-29T00:00:00Z") - p("2028-02-28T00:00:00Z"), day)
        self.assertEqual(p("2027-03-01T00:00:00Z") - p("2027-02-28T00:00:00Z"), day)
        self.assertEqual(p("2100-03-01T00:00:00Z") - p("2100-02-28T00:00:00Z"), day)

    def test_returns_int(self):
        self.assertIs(type(parse_instant("2026-04-02T05:30:00Z")), int)

    def test_independent_of_system_time_zone(self):
        if not hasattr(time, "tzset"):
            self.skipTest("time.tzset not available on this platform")
        samples = ["2026-03-29T01:30:00Z", "2026-10-25T01:30:00+01:00",
                   "2026-03-01T08:30:00+03:30", "1969-07-20T20:17:40Z"]
        old = os.environ.get("TZ")
        try:
            results = []
            for tz in ("UTC", "Asia/Tehran", "America/New_York",
                       "Europe/Brussels", "Pacific/Kiritimati"):
                os.environ["TZ"] = tz
                time.tzset()
                results.append([parse_instant(s) for s in samples])
            for r in results[1:]:
                self.assertEqual(r, results[0])
        finally:
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()

    def test_rejects_malformed_timestamps(self):
        for bad in ["", "2026-04-02T09:00:00", "2026-04-02 09:00:00Z",
                    "2026-04-02T09:00:00+0330", "2026-04-02T09:00Z",
                    "2026-4-2T09:00:00Z", "yesterday"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_instant(bad)


# --------------------------------------------------------------------------
# sort_txs
# --------------------------------------------------------------------------
class SortTxsTests(unittest.TestCase):
    T = "2026-04-02T05:30:00Z"

    def ids_at_same_instant(self, ids):
        rows = sort_txs([mk(i, self.T) for i in ids])
        return [tx["txId"] for _, tx in rows]

    def test_empty(self):
        self.assertEqual(sort_txs([]), [])

    def test_orders_by_real_instant_not_by_string(self):
        txs = [mk("late", "2026-04-02T06:00:00Z"),
               mk("early", "2026-04-02T09:00:00+03:30")]   # 05:30Z
        self.assertEqual([t["txId"] for _, t in sort_txs(txs)], ["early", "late"])

    def test_orders_across_date_boundaries(self):
        txs = [mk("c", "2027-01-01T04:59:59Z"),
               mk("a", "2026-12-31T23:59:58-05:00"),    # 04:59:58Z
               mk("b", "2026-12-31T23:59:59-05:00")]    # 04:59:59Z, ties with c
        self.assertEqual([t["txId"] for _, t in sort_txs(txs)], ["a", "b", "c"])

    def test_tie_broken_by_ordinal_txid(self):
        # '-' < digits < upper case < '_' < lower case
        self.assertEqual(self.ids_at_same_instant(["a", "_", "Z", "9", "-", "A"]),
                         ["-", "9", "A", "Z", "_", "a"])

    def test_numeric_looking_suffixes_are_plain_strings(self):
        self.assertEqual(self.ids_at_same_instant(["E-9", "E-10", "E-1"]),
                         ["E-1", "E-10", "E-9"])
        self.assertEqual(self.ids_at_same_instant(["T-2", "T-10", "T-1"]),
                         ["T-1", "T-10", "T-2"])

    def test_underscore_sorts_between_upper_and_lower_case(self):
        self.assertEqual(self.ids_at_same_instant(["A_1", "AB-1"]), ["AB-1", "A_1"])
        self.assertEqual(self.ids_at_same_instant(["a-1", "B-1"]), ["B-1", "a-1"])
        self.assertEqual(self.ids_at_same_instant(["t-1", "T-1"]), ["T-1", "t-1"])

    def test_tie_across_different_offsets(self):
        txs = [mk("b", "2026-04-02T05:30:00Z"),
               mk("a", "2026-04-02T09:00:00+03:30"),
               mk("c", "2026-04-02T00:30:00-05:00")]
        self.assertEqual([t["txId"] for _, t in sort_txs(txs)], ["a", "b", "c"])

    def test_rows_carry_the_instant_and_the_same_tx_object(self):
        tx = mk("X-1", "2026-04-02T09:00:00+03:30")
        (instant, got), = sort_txs([tx])
        self.assertEqual(instant, parse_instant(tx["at"]))
        self.assertIs(got, tx)

    def test_input_list_is_not_reordered(self):
        txs = [mk("b", "2026-04-02T06:00:00Z"), mk("a", "2026-04-02T05:00:00Z")]
        before = list(txs)
        sort_txs(txs)
        self.assertEqual(txs, before)

    def test_result_does_not_depend_on_file_order(self):
        base = [mk("t%d" % i, "2026-04-0%dT0%d:00:00Z" % (1 + i % 3, i % 5))
                for i in range(30)]
        want = [t["txId"] for _, t in sort_txs(base)]
        rnd = random.Random(1)
        for _ in range(20):
            shuffled = list(base)
            rnd.shuffle(shuffled)
            self.assertEqual([t["txId"] for _, t in sort_txs(shuffled)], want)


# --------------------------------------------------------------------------
# classify_versions
# --------------------------------------------------------------------------
class ClassifyVersionsTests(unittest.TestCase):

    def base_purchase(self, at, tid="P-1", **kw):
        d = dict(type_="purchase", account="A-1", amount=100)
        d.update(kw)
        return mk(tid, at, **d)

    def test_empty(self):
        self.assertEqual(classify_versions([]), [])

    def test_distinct_ids_are_all_originals(self):
        txs = [mk("a", "2026-04-01T00:00:00Z"), mk("b", "2026-04-01T00:00:01Z")]
        self.assertEqual(verdicts(txs), [None, None])

    def test_three_copies_first_in_time_is_the_original(self):
        # file order is deliberately not time order
        txs = [mk("T-1", "2026-03-01T09:10:00+03:30"),
               mk("T-1", "2026-03-01T09:00:00+03:30"),
               mk("T-1", "2026-03-01T09:05:00+03:30")]
        tagged = classify_versions(sort_txs(txs))
        self.assertEqual([t["at"][11:16] for _, t, _ in tagged],
                         ["09:00", "09:05", "09:10"])
        self.assertEqual([v for _, _, v in tagged], [None, "duplicate", "duplicate"])

    def test_original_is_decided_across_offsets(self):
        txs = [mk("T-1", "2026-04-02T06:00:00Z"),
               mk("T-1", "2026-04-02T09:00:00+03:30")]   # 05:30Z, earlier
        tagged = classify_versions(sort_txs(txs))
        self.assertEqual(tagged[0][1]["at"], "2026-04-02T09:00:00+03:30")
        self.assertEqual([v for _, _, v in tagged], [None, "duplicate"])

    def test_only_at_differs_is_duplicate(self):
        txs = [self.base_purchase("2026-04-01T00:00:00Z"),
               self.base_purchase("2026-05-09T12:00:00+03:30")]
        self.assertEqual(verdicts(txs), [None, "duplicate"])

    def test_each_field_difference_is_a_conflict(self):
        first = "2026-04-01T00:00:00Z"
        later = "2026-04-01T00:00:05Z"
        variants = {
            "type": self.base_purchase(later, type_="topup"),
            "accountId": self.base_purchase(later, account="A-2"),
            "amount": self.base_purchase(later, amount=101),
            "originalTxId": self.base_purchase(later, originalTxId="X-9"),
        }
        for field, copy in variants.items():
            with self.subTest(field=field):
                self.assertEqual(verdicts([self.base_purchase(first), copy]),
                                 [None, "conflict"])

    def test_refund_original_txid_cases(self):
        def refund(at, **kw):
            return mk("F-1", at, type_="refund", amount=5, **kw)
        a, b = "2026-04-01T00:00:00Z", "2026-04-01T00:00:05Z"
        self.assertEqual(verdicts([refund(a, originalTxId="P-1"),
                                   refund(b, originalTxId="P-1")]),
                         [None, "duplicate"])
        self.assertEqual(verdicts([refund(a, originalTxId="P-1"),
                                   refund(b, originalTxId="P-2")]),
                         [None, "conflict"])
        self.assertEqual(verdicts([refund(a, originalTxId="P-1"), refund(b)]),
                         [None, "conflict"])        # present vs missing
        self.assertEqual(verdicts([refund(a), refund(b, originalTxId="P-1")]),
                         [None, "conflict"])        # missing vs present
        self.assertEqual(verdicts([refund(a), refund(b)]),
                         [None, "duplicate"])       # both missing
        self.assertEqual(verdicts([refund(a), refund(b, originalTxId=None)]),
                         [None, "duplicate"])       # missing counts as null

    def test_later_versions_are_compared_with_the_original_only(self):
        o = self.base_purchase("2026-04-01T00:00:00Z")
        same = lambda at: self.base_purchase(at)
        diff = lambda at: self.base_purchase(at, amount=999)
        t2, t3 = "2026-04-01T00:00:01Z", "2026-04-01T00:00:02Z"
        self.assertEqual(verdicts([o, diff(t2), same(t3)]),
                         [None, "conflict", "duplicate"])
        self.assertEqual(verdicts([o, same(t2), diff(t3)]),
                         [None, "duplicate", "conflict"])
        # two equal copies that both differ from the original: both conflict
        self.assertEqual(verdicts([o, diff(t2), diff(t3)]),
                         [None, "conflict", "conflict"])

    def test_many_equal_copies(self):
        txs = [self.base_purchase("2026-04-01T00:00:%02dZ" % i) for i in range(6)]
        self.assertEqual(verdicts(txs), [None] + ["duplicate"] * 5)

    def test_txid_is_case_sensitive(self):
        txs = [mk("t-1", "2026-04-01T00:00:00Z"), mk("T-1", "2026-04-01T00:00:01Z")]
        self.assertEqual(verdicts(txs), [None, None])

    def test_other_ids_in_between_do_not_interfere(self):
        txs = [mk("A", "2026-04-01T00:00:00Z"),
               mk("B", "2026-04-01T00:00:01Z", amount=7),
               mk("A", "2026-04-01T00:00:02Z"),
               mk("B", "2026-04-01T00:00:03Z", amount=8),
               mk("C", "2026-04-01T00:00:04Z")]
        self.assertEqual(verdicts(txs),
                         [None, None, "duplicate", "conflict", None])

    def test_keeps_processing_order_length_and_objects(self):
        txs = [mk("B", "2026-04-01T00:00:02Z"),
               mk("A", "2026-04-01T00:00:01Z"),
               mk("A", "2026-04-01T00:00:03Z")]
        rows = sort_txs(txs)
        tagged = classify_versions(rows)
        self.assertEqual(len(tagged), len(txs))
        for (i1, t1), (i2, t2, _) in zip(rows, tagged):
            self.assertEqual(i1, i2)
            self.assertIs(t1, t2)

    def test_input_transactions_are_not_modified(self):
        txs = [mk("A", "2026-04-01T00:00:00Z"), mk("A", "2026-04-01T00:00:01Z")]
        snapshot = json.dumps(txs, sort_keys=True)
        classify_versions(sort_txs(txs))
        self.assertEqual(json.dumps(txs, sort_keys=True), snapshot)


# --------------------------------------------------------------------------
# main.py smoke tests (step 2 only logs to stderr and exits 0)
# --------------------------------------------------------------------------
class MainSmokeTests(unittest.TestCase):

    def run_main(self, feed_path, outdir, env=None):
        e = dict(os.environ)
        if env:
            e.update(env)
        return subprocess.run([sys.executable, MAIN, feed_path, outdir],
                              capture_output=True, text=True, env=e)

    @staticmethod
    def digest(path):
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_wrong_argument_count_exits_2(self):
        r = subprocess.run([sys.executable, MAIN], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)

    def test_empty_feed(self):
        with tempfile.TemporaryDirectory() as d:
            feed = os.path.join(d, "feed.json")
            with open(feed, "w") as f:
                json.dump({"feeBps": 0, "feeRounding": 1, "accounts": [], "txs": []}, f)
            r = self.run_main(feed, os.path.join(d, "out"))
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_bom_and_crlf_are_tolerated_and_outdir_is_created(self):
        with tempfile.TemporaryDirectory() as d:
            feed = os.path.join(d, "feed.json")
            body = json.dumps({"feeBps": 150, "feeRounding": 100,
                               "accounts": [{"accountId": "A-1", "openingBalance": 0}],
                               "txs": [mk("T-1", "2026-04-01T00:00:00Z")]}, indent=2)
            with open(feed, "wb") as f:
                f.write(b"\xef\xbb\xbf" + body.replace("\n", "\r\n").encode("utf-8"))
            out = os.path.join(d, "a", "b", "out")
            r = self.run_main(feed, out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.isdir(out))

    def test_feed_file_is_not_modified(self):
        with tempfile.TemporaryDirectory() as d:
            feed = os.path.join(d, "feed.json")
            with open(feed, "w") as f:
                json.dump({"feeBps": 1, "feeRounding": 1, "accounts": [],
                           "txs": [mk("T-1", "2026-04-01T00:00:00Z")]}, f)
            before = self.digest(feed)
            self.run_main(feed, os.path.join(d, "out"))
            after = self.digest(feed)
            self.assertEqual(before, after)

    def test_output_does_not_depend_on_tz_env(self):
        case = os.path.join(CASES, "04-simultaneous-ordinal-order", "feed.json")
        if not os.path.exists(case):
            self.skipTest("tests/cases/04-... not found")
        outs = []
        with tempfile.TemporaryDirectory() as d:
            for tz in ("UTC", "Asia/Tehran", "America/New_York"):
                r = self.run_main(case, os.path.join(d, "o"), env={"TZ": tz})
                self.assertEqual(r.returncode, 0, r.stderr)
                outs.append(r.stderr)
        self.assertEqual(outs[0], outs[1])
        self.assertEqual(outs[0], outs[2])



    def test_every_case_matches_expected_json(self):
        """Runs main.py on each tests/cases/* and compares result.json with
        expected.json (keys and numeric types included). Skipped while the engine
        does not write result.json yet; once it does, every case must match."""
        if not os.path.isdir(CASES):
            self.skipTest("tests/cases not found")
        names = sorted(d for d in os.listdir(CASES)
                       if os.path.isfile(os.path.join(CASES, d, "feed.json")))
        results, missing = {}, []
        with tempfile.TemporaryDirectory() as tmp:
            for n in names:
                out = os.path.join(tmp, n)
                r = self.run_main(os.path.join(CASES, n, "feed.json"), out)
                self.assertEqual(r.returncode, 0, "%s: %s" % (n, r.stderr))
                rp = os.path.join(out, "result.json")
                if os.path.isfile(rp):
                    with open(rp, encoding="utf-8-sig") as f:
                        results[n] = json.load(f)
                else:
                    missing.append(n)
        if len(missing) == len(names):
            self.skipTest("result.json is not written yet (engine incomplete)")
        self.assertEqual(missing, [], "result.json missing for these cases")
        for n in names:
            with open(os.path.join(CASES, n, "expected.json"), encoding="utf-8") as f:
                want = json.load(f)
            with self.subTest(case=n):
                # dumps() keeps 1 and 1.0 apart, == alone would not
                self.assertEqual(json.dumps(results[n], sort_keys=True),
                                 json.dumps(want, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
