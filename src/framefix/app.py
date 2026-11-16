"""Application entry point, including a noninteractive packaged smoke check."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from framefix import __version__
from framefix.branding import application_icon, set_process_identity
from framefix.ui.main_window import MainWindow
from framefix.ui.theme import STYLE


def main() -> int:
    parser = argparse.ArgumentParser(description="FrameFix offline image editor")
    parser.add_argument("image", nargs="?", type=Path)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--smoke-test", action="store_true", help="Open the UI, exercise loading, then exit"
    )
    parser.add_argument("--screenshot", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    set_process_identity()
    app = QApplication(sys.argv[:1])
    app.setOrganizationName("FrameFix")
    app.setApplicationName("FrameFix")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(application_icon())
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    temporary: Any = None
    if args.smoke_test and args.image is None:
        import tempfile

        from PIL import Image, ImageDraw

        temporary = tempfile.TemporaryDirectory(prefix="framefix-smoke-")
        image = Image.new("RGB", (640, 480), "#e6e2d4")
        draw = ImageDraw.Draw(image)
        draw.rectangle((100, 60, 540, 420), fill="#ffffff", outline="#394e60", width=3)
        for y in range(140, 370, 28):
            draw.line((150, y, 480, y), fill="#536c79", width=3)
        args.image = Path(temporary.name) / "sample.png"
        image.save(args.image)
    if args.image:
        window.open_path(args.image)
    if args.smoke_test or args.screenshot:
        elapsed = 0

        def check() -> None:
            nonlocal elapsed
            elapsed += 50
            if not window.jobs.busy and (window.document is not None or args.image is None):
                if args.screenshot:
                    args.screenshot.parent.mkdir(parents=True, exist_ok=True)
                    window.grab().save(str(args.screenshot))
                window.close()
            elif elapsed > 20000:
                window.jobs.cancel()
                app.exit(1)

        timer = QTimer(window)
        timer.setInterval(50)
        timer.timeout.connect(check)
        timer.start()
    result = app.exec()
    if temporary:
        temporary.cleanup()
    return result
