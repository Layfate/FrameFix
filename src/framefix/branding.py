"""Official artwork shared by source installs and the packaged desktop app."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon


def logo_path() -> Path:
    return Path(__file__).with_name("assets") / "framefix-logo.png"


def application_icon() -> QIcon:
    return QIcon(str(logo_path().with_suffix(".ico")))


def set_process_identity() -> None:
    if sys.platform == "win32":
        import ctypes

        set_app_id = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        set_app_id.argtypes = [ctypes.c_wchar_p]
        set_app_id.restype = ctypes.c_long
        set_app_id("FrameFix.Desktop")
