"""Interactive 360° viewport, equirectangular, and dual-fisheye preview widget."""

from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QImage, QMouseEvent, QPixmap, QWheelEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def _bgr_to_pixmap(bgr: np.ndarray) -> QPixmap:
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    bytes_per_line = ch * w
    qimg = QImage(rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg)


class _ViewportLabel(QLabel):
    """QLabel handling drag pan, scroll zoom, and double-click reset for 360° preview."""

    dragged = Signal(float, float)
    zoomed = Signal(float)
    resetRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._last_pos: QPoint | None = None
        self._source_pixmap: QPixmap | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(360, 220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet(
            "background-color: #070d19; border: 1px solid #26354d; border-radius: 8px; color: #64748b;"
        )
        self.setText("Drop Gear 360 photos or videos to preview & calibrate")

    def set_frame_pixmap(self, pixmap: QPixmap | None) -> None:
        self._source_pixmap = pixmap
        self._apply_scaled()

    def _apply_scaled(self) -> None:
        if self._source_pixmap is None or self._source_pixmap.isNull():
            return
        scaled = self._source_pixmap.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_scaled()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._last_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._last_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            cur = event.position().toPoint()
            dx = cur.x() - self._last_pos.x()
            dy = cur.y() - self._last_pos.y()
            self._last_pos = cur
            self.dragged.emit(float(dx), float(dy))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._last_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.resetRequested.emit()
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta != 0:
            self.zoomed.emit(float(delta))
        event.accept()


class PreviewCanvas(QWidget):
    """Preview panel with 360° interactive look-around, equirectangular, and source modes."""

    viewOptionsChanged = Signal()

    MODE_360 = "360"
    MODE_EQUIRECT = "equirect"
    MODE_SOURCE = "source"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.mode: str = self.MODE_360
        self.view_yaw: float = 0.0
        self.view_pitch: float = 0.0
        self.view_fov: float = 95.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        toolbar = QHBoxLayout()
        self.mode_group = QButtonGroup(self)
        self.btn_360 = QPushButton("360° &Interactive")
        self.btn_equi = QPushButton("&Equirectangular")
        self.btn_src = QPushButton("Dual &Fisheye Source")
        for btn, mode_id in (
            (self.btn_360, self.MODE_360),
            (self.btn_equi, self.MODE_EQUIRECT),
            (self.btn_src, self.MODE_SOURCE),
        ):
            btn.setCheckable(True)
            btn.setProperty("preview_mode", mode_id)
            self.mode_group.addButton(btn)
            toolbar.addWidget(btn)
        self.btn_360.setChecked(True)

        self.btn_360.setToolTip("Drag to look around in 360°, scroll to zoom, double-click to reset")
        self.btn_equi.setToolTip("Inspect full 2:1 stitched equirectangular projection")
        self.btn_src.setToolTip("Inspect raw dual-fisheye source image with calibration circles")

        toolbar.addStretch()

        self.chk_overlay = QCheckBox("Show &Overlay")
        self.chk_overlay.setChecked(True)
        self.chk_overlay.setToolTip("Overlay seam lines (equirectangular) or lens circles (source)")
        toolbar.addWidget(self.chk_overlay)

        self.btn_reset_view = QPushButton("Reset View")
        self.btn_reset_view.setToolTip("Reset 360° camera look direction to front center")
        toolbar.addWidget(self.btn_reset_view)

        layout.addLayout(toolbar)

        self.viewport = _ViewportLabel()
        layout.addWidget(self.viewport, stretch=1)

        self.lbl_info = QLabel("Ready — select a file in the queue to preview.")
        self.lbl_info.setObjectName("PreviewStatus")
        layout.addWidget(self.lbl_info)

        self.mode_group.buttonClicked.connect(self._on_mode_clicked)
        self.chk_overlay.toggled.connect(self.viewOptionsChanged.emit)
        self.btn_reset_view.clicked.connect(self.reset_camera)
        self.viewport.dragged.connect(self._on_drag)
        self.viewport.zoomed.connect(self._on_zoom)
        self.viewport.resetRequested.connect(self.reset_camera)

    def _on_mode_clicked(self, button: QPushButton) -> None:
        self.mode = str(button.property("preview_mode"))
        self.btn_reset_view.setEnabled(self.mode == self.MODE_360)
        self.viewOptionsChanged.emit()

    def _on_drag(self, dx: float, dy: float) -> None:
        if self.mode != self.MODE_360:
            return
        self.view_yaw = ((self.view_yaw - dx * 0.28 + 180.0) % 360.0) - 180.0
        self.view_pitch = max(-85.0, min(85.0, self.view_pitch + dy * 0.25))
        self.viewOptionsChanged.emit()

    def _on_zoom(self, delta: float) -> None:
        if self.mode != self.MODE_360:
            return
        step = -5.0 if delta > 0 else 5.0
        self.view_fov = max(40.0, min(125.0, self.view_fov + step))
        self.viewOptionsChanged.emit()

    def reset_camera(self) -> None:
        self.view_yaw = 0.0
        self.view_pitch = 0.0
        self.view_fov = 95.0
        self.viewOptionsChanged.emit()

    def show_overlay_enabled(self) -> bool:
        return self.chk_overlay.isChecked()

    def display_bgr(self, bgr: np.ndarray | None, status_text: str = "") -> None:
        if bgr is None:
            self.viewport.set_frame_pixmap(None)
            self.viewport.setPixmap(QPixmap())
            self.viewport.setText("Drop Gear 360 photos or videos to preview & calibrate")
        else:
            self.viewport.setText("")
            self.viewport.set_frame_pixmap(_bgr_to_pixmap(bgr))
        if status_text:
            self.lbl_info.setText(status_text)
