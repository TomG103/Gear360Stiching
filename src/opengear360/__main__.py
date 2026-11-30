"""Unified application entrypoint for OpenGear360 (GUI and CLI)."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import sys

from opengear360 import APP_ID, APP_NAME, __version__


def _find_icon_path() -> Path | None:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "icons" / "opengear360.png")
    pkg_root = Path(__file__).resolve().parents[2]
    candidates.append(pkg_root / "assets" / "icons" / "opengear360.png")
    candidates.append(Path("/usr/share/icons/hicolor/512x512/apps") / f"{APP_ID}.png")
    for p in candidates:
        if p.is_file():
            return p
    return None


def _should_run_cli(argv: list[str]) -> bool:
    cli_flags = {"--cli", "--version", "-v", "-h", "--help"}
    return any(arg in cli_flags for arg in argv[1:])


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if _should_run_cli(args):
        from opengear360.cli import run_cli

        return run_cli(args[1:])

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Ensure crisp rendering across fractional DPI scales
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from opengear360.ui.main_window import MainWindow
    from opengear360.ui.theme import apply_dark_theme

    app = QApplication(args)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    apply_dark_theme(app)

    icon_path = _find_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))

    initial_files = [a for a in args[1:] if not a.startswith("-")]
    window = MainWindow(initial_files=initial_files)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
