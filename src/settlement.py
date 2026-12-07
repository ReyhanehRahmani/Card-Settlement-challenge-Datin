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
