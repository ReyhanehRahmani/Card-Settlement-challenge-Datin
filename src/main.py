#!/usr/bin/env python3
"""Card settlement - entry point.

Usage: python3 src/main.py FEED_JSON OUTDIR

Step 1: parse arguments and read the feed.
Step 2: order the rows and tag duplicate/conflict versions.
The rest of the engine, result.json and index.html come in the next steps.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from settlement import sort_txs, classify_versions  # noqa: E402


def load_feed(path):
    """Read the feed file as UTF-8 (BOM tolerated) and return the parsed JSON."""
    with open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8-sig"))


def main(argv):
    if len(argv) != 3:
        sys.stderr.write("usage: main.py FEED_JSON OUTDIR\n")
        return 2
    feed_path, outdir = argv[1], argv[2]
    feed = load_feed(feed_path)
    os.makedirs(outdir, exist_ok=True)  # the judge pre-creates it; harmless otherwise
    sys.stderr.write(
        "loaded feed: %d accounts, %d txs, feeBps=%s, feeRounding=%s, refundWindowDays=%s\n"
        % (len(feed.get("accounts", [])), len(feed.get("txs", [])),
           feed.get("feeBps"), feed.get("feeRounding"), feed.get("refundWindowDays"))
    )
    tagged = classify_versions(sort_txs(feed.get("txs", [])))
    for _, tx, verdict in tagged:
        sys.stderr.write("  %s %s\n" % (tx["txId"], verdict or "original"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
