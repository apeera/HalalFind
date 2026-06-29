#!/bin/bash
# HalalFind daily discovery: scrape new reels, then auto-import reel-asserted hidden halal.
cd /Users/alipeera/Developer/HalalFind/scripts
PY=/Users/alipeera/.pyenv/shims/python3
$PY discover_all.py --social --no-facebook --verify
$PY auto_import_reel_leads.py
