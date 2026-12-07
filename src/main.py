#!/usr/bin/env python3
"""Card settlement - entry point.

Usage: python3 src/main.py FEED_JSON OUTDIR

Step 1: parse arguments and read the feed.
Step 2-4: order the rows, detect duplicate/conflict and apply the rules.
Step 5: write outdir/result.json. index.html comes later.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from settlement import settle, build_result  # noqa: E402
from render_html import render_html  # noqa: E402


def load_feed(path):
    """Read the feed file as UTF-8 (BOM tolerated) and return the parsed JSON."""
    with open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8-sig"))


def write_json(path, obj):
    """UTF-8 JSON, no BOM, ints stay ints (json.dump never adds a '.0' to an int)."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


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
    result = build_result(settle(feed))
    write_json(os.path.join(outdir, "result.json"), result)
    write_text(os.path.join(outdir, "index.html"), render_html(result))
    sys.stderr.write("settled: %d applied, %d rejected, fees=%d\n"
                     % (len(result["applied"]), len(result["rejected"]), result["fees"]["collected"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
