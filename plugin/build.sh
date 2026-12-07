#!/usr/bin/env bash
# Build a source Elyx archive (ZIP) for exteraGram.
#
# The pure-Python MAX engine lives in the repository-level vendor/ tree. It is
# copied into the artifact at build time and never committed under plugin/.
set -euo pipefail
cd "$(dirname "$0")"

repo_root="$(cd .. && pwd)"
rm -rf vendor
python3 - "$repo_root/vendor" "$PWD/vendor" <<'PY'
import os
import shutil
import sys

source, target = sys.argv[1], sys.argv[2]


def ignore(directory, names):
    return [name for name in names if name == "__pycache__" or name.endswith(".pyc")]


shutil.copytree(source, target, ignore=ignore)
PY

rm -f maxgram.plugin maxgram.elyx
python3 - <<'PY'
import os
import zipfile

ROOT_FILES = ("refmap.yml", "metainfo.yml", "main.py", "embedded_backend.py", "daemon_client.py", "virtual_chats.py")
ROOT_DIRS = ("vendor",)


def add_directory(archive: zipfile.ZipFile, path: str) -> None:
    arcname = path.replace(os.sep, "/").rstrip("/") + "/"
    archive.writestr(arcname, b"")
    for name in sorted(os.listdir(path)):
        child = os.path.join(path, name)
        if os.path.isdir(child):
            if name == "__pycache__":
                continue
            add_directory(archive, child)
        elif not name.endswith(".pyc"):
            archive.write(child, child.replace(os.sep, "/"))


with zipfile.ZipFile("maxgram.plugin", "w", zipfile.ZIP_DEFLATED) as archive:
    for filename in ROOT_FILES:
        archive.write(filename, filename)
    for dirname in ROOT_DIRS:
        add_directory(archive, dirname)

# .elyx is the canonical Elyx extension; .plugin keeps the existing install
# flow working. Both files contain the same archive.
with open("maxgram.plugin", "rb") as source, open("maxgram.elyx", "wb") as target:
    target.write(source.read())
PY

echo "built $(pwd)/maxgram.plugin"
echo "built $(pwd)/maxgram.elyx"
