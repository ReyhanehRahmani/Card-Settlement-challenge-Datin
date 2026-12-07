#!/bin/bash
# Entry point: bash run.sh /abs/feed.json /abs/outdir
export PYTHONDONTWRITEBYTECODE=1
exec python3 "$(dirname "$0")/src/main.py" "$@"
