# Card settlement – notes for the coding agent

## Build and run
- Pure Python 3 (standard library only). No `setup.sh`, nothing to install.
- Run: `bash run.sh FEED_JSON OUTDIR` (calls `python3 src/main.py FEED_JSON OUTDIR`).
- It must write `OUTDIR/result.json` and `OUTDIR/index.html`. Never write inside the project folder or the feed's folder.

## Rules of this challenge (do not "simplify" them)
- Money is integers only. No float, no `round()`, no early truncation.
  Purchase fee: `((2*amount*feeBps + 10000*R) // (20000*R)) * R`, R = feeRounding (exact halves go up).
  `feeBps == 0` means fee 0.
- Processing order: real UTC instant of `at` (never the raw string, never the system time zone), ties by `txId`
  compared ordinally (code point order: `-` < digits < upper case < `_` < lower case; `E-10` before `E-9`, `B-1` before `a-1`).
  File order must not matter. `accounts` in the output are sorted the same ordinal way.
- Versions of one `txId`: the first in processing order is the original, even if it is rejected later.
  Every later version is compared with the original only, on `type`, `accountId`, `amount`, `originalTxId`
  (missing = null, `at` is not compared): equal -> `duplicate`, otherwise `conflict`. Such a row never goes further.
- Check order for an original: unknown_account -> invalid_amount (amount <= 0) -> type rules.
  - topup: add to balance.
  - purchase: insufficient_funds if balance < amount + fee (equal is fine); else subtract both, add fee to feesPaid.
  - refund: `originalTxId` must be an already APPLIED purchase of the SAME account earlier in processing order,
    else unknown_original; then refund_exceeds if amount > purchase amount minus applied refunds so far (equal is fine);
    then add to balance. The fee is never returned. No balance check.
- A rejected row changes nothing (balance, feesPaid, totals, refund ceiling).
- Every input row appears exactly once in `applied` or `rejected`, in processing order.
- `result.json` has exactly: accounts, fees, applied, rejected, totals. Integers only (no `1.0`).
- Output must be identical for any row order and any `TZ`.

## How to check after every change
1. `bash test.sh` (unit tests in `src/test_settlement.py`).
2. `python3 selfcheck.py` (runs `samples/` and `tests/cases/*` through `run.sh` and compares like the judge).
3. If a case in `tests/cases` fails, check the code first, then re-derive that `expected.json` number by hand from the rules above.
