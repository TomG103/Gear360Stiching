"""Offscreen GUI smoke tests for PySide6 MainWindow, preview modes, and BatchWorker."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import cv2
import numpy as np
from PySide6.QtWidgets import QApplication

from conftest import forward_project_dual_fisheye
from opengear360.ui.main_window import MainWindow
from opengear360.ui.theme import apply_dark_theme
from opengear360.ui.widgets.preview_canvas import PreviewCanvas


def _ensure_qapp() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    apply_dark_theme(app)  # type: ignore[arg-type]
    return app  # type: ignore[return-value]


def test_gui_preview_and_batch_worker(tmp_path: Path, synthetic_equirect: np.ndarray) -> None:
    app = _ensure_qapp()

    dual = forward_project_dual_fisheye(synthetic_equirect, src_w=800, src_h=400)
    src_jpg = tmp_path / "gear360_sample.jpg"
    out_dir = tmp_path / "out"
    cv2.imwrite(str(src_jpg), dual)

    win = MainWindow(initial_files=[str(src_jpg)])
    win.edit_out_dir.setText(str(out_dir))
    win.spin_scale.setValue(50)

    # Exercise all 3 preview modes
    for mode_btn in (
        win.preview_canvas.btn_360,
        win.preview_canvas.btn_equi,
        win.preview_canvas.btn_src,
    ):
        mode_btn.click()
        app.processEvents()
        win._render_preview_now()
        assert win.preview_canvas.viewport.pixmap() is not None

    # Switch back to 360 view & verify mode state
    win.preview_canvas.btn_360.click()
    assert win.preview_canvas.mode == PreviewCanvas.MODE_360

    # Run batch worker synchronously via QThread.wait
    win._start_batch()
    assert win.worker is not None
    assert win.worker.wait(30000)
    app.processEvents()

    out_jpg = out_dir / "gear360_sample_stitched.jpg"
    assert out_jpg.is_file()
    raw = out_jpg.read_bytes()
    assert b'GPano:ProjectionType="equirectangular"' in raw
    win.close()
