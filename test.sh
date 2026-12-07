#!/usr/bin/env bash
# Unit tests (optional file in the zip). Run from anywhere: bash test.sh
set -e
cd "$(dirname "$0")"
python3 -m unittest discover -s src -p "test_*.py" -v
