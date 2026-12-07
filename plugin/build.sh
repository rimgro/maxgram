#!/usr/bin/env bash
# Build the installable exteraGram plugin archive: maxgram.plugin (a zip).
set -euo pipefail
cd "$(dirname "$0")"

rm -f maxgram.plugin
if command -v zip >/dev/null 2>&1; then
  zip -q maxgram.plugin maxgram.py
else
  python3 - <<'PY'
import zipfile
with zipfile.ZipFile("maxgram.plugin", "w", zipfile.ZIP_DEFLATED) as archive:
    archive.write("maxgram.py")
PY
fi
echo "built $(pwd)/maxgram.plugin"
