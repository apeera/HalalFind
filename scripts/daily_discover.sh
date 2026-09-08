#!/bin/bash
# Bismillah Eats daily discovery: scrape new reels, then auto-import reel-asserted hidden halal.
# Portable: runs from wherever the repo lives; uses the python3 on PATH unless PY is set.
# For the full weekly catch-up (closed places, cuisine, new Places, verify) use refresh_data.py.
cd "$(dirname "$0")" || exit 1
PY="${PY:-$(command -v python3)}"
"$PY" discover_all.py --social --no-facebook --verify
"$PY" auto_import_reel_leads.py
