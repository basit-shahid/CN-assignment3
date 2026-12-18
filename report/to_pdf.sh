#!/usr/bin/env bash
# Render report/out/*.html to PDF with headless Chromium.
set -euo pipefail
cd "$(dirname "$0")/out"
for f in *.html; do
  chromium --headless --disable-gpu --no-pdf-header-footer --print-to-pdf="${f%.html}.pdf" "file://$PWD/$f" 2>/dev/null
done
ls -l *.pdf
