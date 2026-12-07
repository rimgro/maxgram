"""maxgram: a MAX messenger bridge with a daemon, CLI, and exteraGram plugin."""

from __future__ import annotations

import os
import sys

__version__ = "0.2.0"


def vendor_path() -> str | None:
    """Return the repository ``vendor/`` directory when it exists.

    The vendored engine is used from a git checkout or an editable install so
    that the daemon and tests do not require ``pip install aiomaxuser``. It is
    appended (never prepended) to ``sys.path`` so an explicitly installed
    package keeps priority over the bundled copy.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidate = os.path.join(root, "vendor")
    return candidate if os.path.isdir(candidate) else None


def _install_vendor_path() -> str | None:
    path = vendor_path()
    if path is not None and path not in sys.path:
        sys.path.append(path)
    return path


VENDOR_PATH = _install_vendor_path()
