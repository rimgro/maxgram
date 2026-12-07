"""Build and Python 3.10 compatibility checks for the shipped artifact."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"

def test_plugin_and_vendor_compile_on_this_python():
    # The test venv is Python 3.10; compiling here catches 3.12-only syntax.
    paths = sorted(PLUGIN.glob("*.py")) + sorted((ROOT / "vendor").rglob("*.py"))
    assert paths
    for path in paths:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")


def test_build_archive_has_elyx_layout_and_vendored_engine():
    subprocess.run(["bash", str(PLUGIN / "build.sh")], cwd=str(ROOT), check=True, timeout=120)

    for artifact in (PLUGIN / "maxgram.plugin", PLUGIN / "maxgram.elyx"):
        assert artifact.is_file()
        with zipfile.ZipFile(artifact) as archive:
            names = set(archive.namelist())
            assert {"refmap.yml", "metainfo.yml", "main.py", "embedded_backend.py", "daemon_client.py", "virtual_chats.py"} <= names
            assert "vendor/aiomaxuser/__init__.py" in names
            assert "vendor/aiomaxuser/client.py" in names
            assert "vendor/aiomaxuser/LICENSE" in names
            assert "vendor/__init__.py" in names
            assert "vendor/msgpack/__init__.py" in names
            assert "vendor/msgpack/COPYING" in names
            assert "vendor/maxgram_lz4.py" in names
            assert not any("__pycache__" in name or name.endswith(".pyc") for name in names)

            # The archive root must not have an extra wrapper directory.
            assert "refmap.yml" in names
            assert not any(name.startswith("maxgram_plugin/") for name in names)

            info = archive.getinfo("vendor/msgpack/fallback.py")
            assert info.file_size > 0


def test_built_entry_module_compiles_with_current_python():
    subprocess.run(["bash", str(PLUGIN / "build.sh")], cwd=str(ROOT), check=True, timeout=120)
    with zipfile.ZipFile(PLUGIN / "maxgram.plugin") as archive:
        source = archive.read("main.py").decode("utf-8")
    compile(source, "archive:main.py", "exec")


def test_extracted_archive_is_self_contained(tmp_path):
    subprocess.run(["bash", str(PLUGIN / "build.sh")], cwd=str(ROOT), check=True, timeout=120)
    target = tmp_path / "maxgram_archive"
    with zipfile.ZipFile(PLUGIN / "maxgram.plugin") as archive:
        archive.extractall(target)

    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(target)!r})\n"
        "from vendor.aiomaxuser.transport import protocol\n"
        "assert protocol.PROTOCOL_VERSION == 10\n"
        "import embedded_backend\n"
        "client = embedded_backend.default_client_factory('token', 'device')\n"
        "assert client is not None\n"
        "print('ok')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(target),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "ok"
