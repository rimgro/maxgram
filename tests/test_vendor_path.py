"""The vendored engine must be reachable from a checkout/editable install."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import maxgram

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor"


def _site_packages() -> str:
    for entry in sys.path:
        if entry.endswith("site-packages"):
            return entry
    raise AssertionError("no site-packages on sys.path")


def test_maxgram_import_adds_vendor_to_sys_path():
    assert maxgram.VENDOR_PATH == str(VENDOR)
    assert str(VENDOR) in sys.path


def test_vendored_engine_wins_when_vendor_is_ahead_of_site_packages():
    """Isolate from the dev venv's PyPI aiomaxuser while keeping its deps."""
    script = textwrap.dedent(
        f"""
        import sys

        repo = {str(ROOT)!r}
        vendor = {str(VENDOR)!r}
        site = {_site_packages()!r}
        sys.path = [repo, vendor, site] + [
            entry for entry in sys.path if entry not in (repo, vendor, site)
        ]

        import maxgram
        assert maxgram.VENDOR_PATH == vendor, maxgram.VENDOR_PATH

        from maxgram.backends import aiomaxuser_backend  # noqa: F401

        import aiomaxuser
        import maxgram_lz4
        import msgpack

        for module in (aiomaxuser, maxgram_lz4, msgpack):
            assert module.__file__.startswith(vendor), (module.__name__, module.__file__)
        print("ok")
        """
    )
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    proc = subprocess.run(
        [sys.executable, "-S", "-c", script],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "ok"


def test_backend_imports_resolve_from_vendor_without_pypi_aiomaxuser():
    script = textwrap.dedent(
        f"""
        import sys

        repo = {str(ROOT)!r}
        vendor = {str(VENDOR)!r}
        site = {_site_packages()!r}
        sys.path = [repo, vendor, site] + [
            entry for entry in sys.path if entry not in (repo, vendor, site)
        ]

        from maxgram.backends.aiomaxuser_backend import AIMaxUserBackend
        import aiomaxuser

        assert aiomaxuser.__file__.startswith(vendor)
        backend = AIMaxUserBackend("token", "device")
        assert backend.name == "aiomaxuser"
        print("ok")
        """
    )
    proc = subprocess.run(
        [sys.executable, "-S", "-c", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "ok"


def test_import_engine_prefers_vendor_even_when_site_packages_is_first():
    script = textwrap.dedent(
        f"""
        import sys

        repo = {str(ROOT)!r}
        vendor = {str(VENDOR)!r}
        site = {_site_packages()!r}
        # Normal maxgram behaviour: vendor is appended after site-packages.
        sys.path = [repo, site] + [
            entry for entry in sys.path if entry not in (repo, site)
        ]

        import maxgram
        assert sys.path.index(vendor) > sys.path.index(site)

        from maxgram.backends.aiomaxuser_backend import import_engine
        import_engine()

        import aiomaxuser
        assert aiomaxuser.__file__.startswith(vendor), aiomaxuser.__file__
        print("ok")
        """
    )
    proc = subprocess.run(
        [sys.executable, "-S", "-c", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "ok"

