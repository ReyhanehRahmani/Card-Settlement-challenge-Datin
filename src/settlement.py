"""Settlement engine, step 2: ordering and duplicate/conflict detection."""
import re
from datetime import datetime, timedelta, timezone

_AT_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(Z|[+-]\d{2}:\d{2})$"
)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def parse_instant(at):
    """Return the real UTC instant of `at` as integer seconds since the epoch.

    Never uses the system time zone and never compares the raw string.
    """
    m = _AT_RE.match(at)
    if not m:
        raise ValueError("bad timestamp: %r" % (at,))
    y, mo, d, h, mi, s, off = m.groups()
    if off == "Z":
        delta = timedelta(0)
    else:
        sign = 1 if off[0] == "+" else -1
        delta = sign * timedelta(hours=int(off[1:3]), minutes=int(off[4:6]))
    local = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s),
                     tzinfo=timezone(delta))
    diff = local - _EPOCH
    return diff.days * 86400 + diff.seconds


def sort_txs(txs):
    """Processing order: real UTC instant, ties by txId.

    Python compares str by code point, which is the ordinal comparison the
    task asks for (no locale, no case folding). Each row is a (instant, tx)
    pair so later steps do not need to parse `at` again.
    """
    rows = [(parse_instant(tx["at"]), tx) for tx in txs]
    rows.sort(key=lambda r: (r[0], r[1]["txId"]))
    return rows


_DUP_FIELDS = ("type", "accountId", "amount", "originalTxId")


def _identity(tx):
    # a missing originalTxId counts as null; `at` is never compared
    return tuple(tx.get(f) for f in _DUP_FIELDS)


def classify_versions(rows):
    """Walk rows in processing order and tag each one.

    Returns a list of (instant, tx, verdict) where verdict is:
      None         - first version of its txId (the original, goes on to the
                     later checks even if it is rejected there)
      "duplicate"  - later version equal to the original on all four fields
      "conflict"   - later version differing in at least one of them
    Later versions are compared only with the original, never with each other.
    """
    originals = {}
    out = []
    for instant, tx in rows:
        tid = tx["txId"]
        if tid not in originals:
            originals[tid] = _identity(tx)
            out.append((instant, tx, None))
        elif _identity(tx) == originals[tid]:
            out.append((instant, tx, "duplicate"))
        else:
            out.append((instant, tx, "conflict"))
    return out


def compute_fee(amount, fee_bps, fee_rounding):
    """Purchase fee in whole toman, integers only.

    fee = ((2*amount*feeBps + 10000*R) // (20000*R)) * R

    That is amount*feeBps/10000 rounded to the nearest multiple of R with
    exact halves going up. Python ints are arbitrary precision, so there is
    no overflow. No round(), no float, nothing truncated in between.
    `amount` is expected to be positive (invalid_amount is checked earlier).
    """
    if fee_bps == 0:
        return 0
    r = fee_rounding
    return ((2 * amount * fee_bps + 10000 * r) // (20000 * r)) * r


class Settlement(object):
    """Plain holder for the outcome of one run (step 5 turns it into result.json)."""

    def __init__(self, balances, opening, fees_paid, applied, rejected, totals):
        self.balances = balances      # accountId -> final balance
        self.opening = opening        # accountId -> opening balance
        self.fees_paid = fees_paid    # accountId -> total fees paid
        self.applied = applied        # [{txId, type, amount, fee}] in processing order
        self.rejected = rejected      # [{txId, reason}] in processing order
        self.totals = totals          # {topup, purchase, refund}


def settle(feed):
    """Apply the rules of section 4, in order, to every row of the feed.

    Check order for each row (the first failing check is the only reason):
      duplicate/conflict -> unknown_account -> invalid_amount ->
      purchase: insufficient_funds
      refund:   unknown_original -> [out_of_window, phase 2] -> refund_exceeds
    A rejected row changes no balance, fee or total.
    """
    fee_bps = feed["feeBps"]
    fee_rounding = feed["feeRounding"]
    refund_window_days = feed.get("refundWindowDays")  # phase 2; None = no deadline

    opening = {a["accountId"]: a["openingBalance"] for a in feed["accounts"]}
    balances = dict(opening)
    fees_paid = {k: 0 for k in opening}
    applied, rejected = [], []
    totals = {"topup": 0, "purchase": 0, "refund": 0}
    # applied purchases only: txId -> {"account", "amount", "refunded", "at"}
    purchases = {}

    def reject(tx, reason):
        rejected.append({"txId": tx["txId"], "reason": reason})

    def accept(tx, fee):
        applied.append({"txId": tx["txId"], "type": tx["type"],
                        "amount": tx["amount"], "fee": fee})
        totals[tx["type"]] += tx["amount"]

    for instant, tx, verdict in classify_versions(sort_txs(feed["txs"])):
        if verdict is not None:                      # duplicate / conflict
            reject(tx, verdict)
            continue
        acct, amount, kind = tx["accountId"], tx["amount"], tx["type"]
        if acct not in balances:
            reject(tx, "unknown_account")
            continue
        if amount <= 0:
            reject(tx, "invalid_amount")
            continue

        if kind == "topup":
            balances[acct] += amount
            accept(tx, 0)

        elif kind == "purchase":
            fee = compute_fee(amount, fee_bps, fee_rounding)
            if balances[acct] < amount + fee:        # exactly equal is enough
                reject(tx, "insufficient_funds")
                continue
            balances[acct] -= amount + fee
            fees_paid[acct] += fee
            purchases[tx["txId"]] = {"account": acct, "amount": amount,
                                     "refunded": 0, "at": instant}
            accept(tx, fee)

        else:  # refund
            orig = purchases.get(tx.get("originalTxId"))
            # only an applied purchase of the same account, earlier in processing order
            if orig is None or orig["account"] != acct:
                reject(tx, "unknown_original")
                continue
            # Phase 2: a refund deadline, in whole seconds, calendar-agnostic.
            if (refund_window_days is not None
                    and instant - orig["at"] > refund_window_days * 86400):
                reject(tx, "out_of_window")
                continue
            if amount > orig["amount"] - orig["refunded"]:
                reject(tx, "refund_exceeds")         # the whole refund is rejected
                continue
            orig["refunded"] += amount               # only applied refunds count
            balances[acct] += amount                 # the purchase fee is never returned
            accept(tx, 0)

    return Settlement(balances, opening, fees_paid, applied, rejected, totals)


def build_result(res):
    """Assemble the five-key result.json object from a Settlement.

    Everything here is int / str / list / dict only. Accounts are sorted by
    accountId with plain code-point comparison (same rule as txId).
    """
    accounts = [
        {"accountId": aid,
         "openingBalance": res.opening[aid],
         "balance": res.balances[aid],
         "feesPaid": res.fees_paid[aid]}
        for aid in sorted(res.opening)
    ]
    return {
        "accounts": accounts,
        "fees": {"collected": sum(a["feesPaid"] for a in accounts)},
        "applied": res.applied,
        "rejected": res.rejected,
        "totals": {"topup": res.totals["topup"],
                   "purchase": res.totals["purchase"],
                   "refund": res.totals["refund"]},
    }
