#!/usr/bin/env python3
"""Card settlement - entry point.

Usage: python3 src/main.py FEED_JSON OUTDIR

Step 1 (skeleton): parse arguments and read the feed. The settlement engine,
result.json and index.html are added in the next steps.
"""
import json
import os
import sys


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
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
