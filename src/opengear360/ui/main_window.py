"""Main desktop window for OpenGear360."""

from __future__ import annotations

import logging
from pathlib import Path
import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from opengear360 import APP_NAME, APP_URL, __version__
from opengear360.cli import VIDEO_EXTENSIONS
from opengear360.core.calibration import CalibrationParams, CalibrationStore
from opengear360.core.camera_profiles import detect_camera_model, get_profile
from opengear360.core.preview import (
    draw_lens_overlay,
    draw_seam_overlay,
    render_rectilinear_view,
)
from opengear360.core.stitcher import Gear360Stitcher, load_dual_fisheye_image
from opengear360.core.video import find_ffmpeg
from opengear360.ui.theme import SectionCard
from opengear360.ui.widgets.calibration_panel import CalibrationPanel
from opengear360.ui.widgets.drop_list import DropListWidget
from opengear360.ui.widgets.preview_canvas import PreviewCanvas
from opengear360.ui.worker import BatchJobConfig, BatchWorker

logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    """Three-pane studio window for Gear 360 photo & video stitching."""

    def __init__(self, initial_files: list[str] | None = None) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1380, 860)
        self.setMinimumSize(1080, 680)

        self.store = CalibrationStore()
        self.preview_stitcher = Gear360Stitcher("Gear 360 (2017)")
        self._current_source_path: Path | None = None
        self._current_source_bgr: np.ndarray | None = None
        self._detected_camera_model: str = "Gear 360 (2017)"
        self._cached_equirect: np.ndarray | None = None
        self._cached_equirect_key: tuple[object, ...] | None = None
        self.worker: BatchWorker | None = None

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(75)
        self._preview_timer.timeout.connect(self._render_preview_now)

        self._build_menu()
        self._build_ui()
        self._load_calibration_for_current()

        if find_ffmpeg() is None:
            self.append_log(
                "Note: FFmpeg was not detected on PATH. Photo stitching works normally; "
                "install FFmpeg to enable MP4 video stitching."
            )

        if initial_files:
            added = self.file_list.add_paths(initial_files)
            if added > 0:
                self.file_list.setCurrentRow(0)

        self._update_button_states()

    def _build_menu(self) -> None:
        bar = self.menuBar()

        file_menu = bar.addMenu("&File")
        act_add_files = QAction("Add &Files...", self)
        act_add_files.setShortcut(QKeySequence.StandardKey.Open)
        act_add_files.triggered.connect(self._add_files_dialog)
        file_menu.addAction(act_add_files)

        act_add_folder = QAction("Add Fol&der...", self)
        act_add_folder.triggered.connect(self._add_folder_dialog)
        file_menu.addAction(act_add_folder)

        act_out_dir = QAction("Choose &Output Folder...", self)
        act_out_dir.triggered.connect(self._choose_output_dir)
        file_menu.addAction(act_out_dir)

        file_menu.addSeparator()
        act_quit = QAction("&Quit", self)
        act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        act_quit.triggered.connect(self.close)
        file_menu.addAction(act_quit)

        calib_menu = bar.addMenu("&Calibration")
        act_align = QAction("&Auto-Align Selected Photo", self)
        act_align.triggered.connect(self._run_auto_align)
        calib_menu.addAction(act_align)

        act_save = QAction("&Save as Default", self)
        act_save.triggered.connect(self._save_default_calibration)
        calib_menu.addAction(act_save)

        act_reset = QAction("&Reset to Defaults", self)
        act_reset.triggered.connect(self._reset_calibration)
        calib_menu.addAction(act_reset)

        calib_menu.addSeparator()
        act_import = QAction("&Import Preset...", self)
        act_import.triggered.connect(self._import_preset)
        calib_menu.addAction(act_import)

        act_export = QAction("&Export Preset...", self)
        act_export.triggered.connect(self._export_preset)
        calib_menu.addAction(act_export)

        help_menu = bar.addMenu("&Help")
        act_about = QAction(f"&About {APP_NAME}", self)
        act_about.triggered.connect(self._show_about)
        help_menu.addAction(act_about)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(12, 10, 12, 10)
        root_layout.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        root_layout.addWidget(splitter, stretch=1)

        # ---- Left Pane: Media Queue + Export Settings ----
        left_pane = QWidget()
        left_pane.setMinimumWidth(300)
        left_pane.setMaximumWidth(380)
        left_layout = QVBoxLayout(left_pane)
        left_layout.setContentsMargins(0, 0, 4, 0)
        left_layout.setSpacing(10)

        queue_card = SectionCard("Media Queue")
        lbl_hint = QLabel("Drag & drop Gear 360 photos or MP4 videos:")
        lbl_hint.setObjectName("SubtleHint")
        lbl_hint.setTextFormat(Qt.TextFormat.PlainText)
        queue_card.body_layout.addWidget(lbl_hint)

        self.file_list = DropListWidget()
        self.file_list.setToolTip("Queued photos and videos. Press Delete to remove selected items.")
        queue_card.body_layout.addWidget(self.file_list, stretch=1)

        q_btn_grid = QGridLayout()
        q_btn_grid.setContentsMargins(0, 0, 0, 0)
        q_btn_grid.setSpacing(6)
        self.btn_add_files = QPushButton("&Add Files...")
        self.btn_add_folder = QPushButton("Add &Folder...")
        self.btn_remove = QPushButton("Remove Selected")
        self.btn_clear = QPushButton("C&lear Queue")
        self.btn_add_files.setToolTip("Browse for Gear 360 photos or videos")
        self.btn_add_folder.setToolTip("Add all supported media inside a folder")
        self.btn_remove.setToolTip("Remove selected items from the queue")
        self.btn_clear.setToolTip("Clear the entire queue")
        q_btn_grid.addWidget(self.btn_add_files, 0, 0)
        q_btn_grid.addWidget(self.btn_add_folder, 0, 1)
        q_btn_grid.addWidget(self.btn_remove, 1, 0)
        q_btn_grid.addWidget(self.btn_clear, 1, 1)
        queue_card.body_layout.addLayout(q_btn_grid)
        left_layout.addWidget(queue_card, stretch=1)

        export_card = SectionCard("Export Settings")
        lbl_out = QLabel("Output Folder:")
        export_card.body_layout.addWidget(lbl_out)

        self.edit_out_dir = QLineEdit()
        self.edit_out_dir.setPlaceholderText("Same folder as source")
        self.edit_out_dir.setReadOnly(True)
        export_card.body_layout.addWidget(self.edit_out_dir)

        out_btn_row = QHBoxLayout()
        out_btn_row.setSpacing(6)
        self.btn_browse_out = QPushButton("Browse...")
        self.btn_clear_out = QPushButton("Use Source Folder")
        self.btn_clear_out.setToolTip("Reset output folder to same directory as input files")
        out_btn_row.addWidget(self.btn_browse_out, stretch=1)
        out_btn_row.addWidget(self.btn_clear_out, stretch=1)
        export_card.body_layout.addLayout(out_btn_row)

        export_form = QFormLayout()
        export_form.setContentsMargins(0, 4, 0, 0)
        export_form.setHorizontalSpacing(10)
        export_form.setVerticalSpacing(8)
        export_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        export_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.spin_scale = QSpinBox()
        self.spin_scale.setRange(10, 100)
        self.spin_scale.setValue(100)
        self.spin_scale.setSuffix("%")
        self.spin_scale.setToolTip("Output resolution percentage relative to native source width")
        export_form.addRow("Output Scale:", self.spin_scale)

        self.combo_format = QComboBox()
        self.combo_format.setMinimumWidth(0)
        self.combo_format.addItem("JPEG (.jpg)", "jpg")
        self.combo_format.addItem("PNG (.png)", "png")
        export_form.addRow("Photo Format:", self.combo_format)

        self.spin_quality = QSpinBox()
        self.spin_quality.setRange(50, 100)
        self.spin_quality.setValue(95)
        self.spin_quality.setSuffix("%")
        export_form.addRow("JPEG Quality:", self.spin_quality)

        self.spin_crf = QSpinBox()
        self.spin_crf.setRange(14, 32)
        self.spin_crf.setValue(20)
        self.spin_crf.setToolTip("Lower CRF = higher video quality and larger files (18-22 recommended)")
        export_form.addRow("Video CRF:", self.spin_crf)

        export_card.body_layout.addLayout(export_form)

        self.chk_auto_align_batch = QCheckBox("Auto-align each item during batch")
        self.chk_auto_align_batch.setToolTip("Run 3D seam alignment individually on every photo/video in batch")
        export_card.body_layout.addWidget(self.chk_auto_align_batch)

        left_layout.addWidget(export_card)

        # Action bar
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.btn_start = QPushButton("&Start Batch")
        self.btn_start.setObjectName("PrimaryButton")
        self.btn_start.setMinimumHeight(36)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("DangerButton")
        self.btn_cancel.setMinimumHeight(36)
        self.btn_cancel.setEnabled(False)
        action_row.addWidget(self.btn_start, stretch=1)
        action_row.addWidget(self.btn_cancel)
        left_layout.addLayout(action_row)

        splitter.addWidget(left_pane)

        # ---- Center Pane: Interactive 360° Preview ----
        center_wrap = QWidget()
        center_layout = QVBoxLayout(center_wrap)
        center_layout.setContentsMargins(4, 0, 4, 0)
        self.preview_canvas = PreviewCanvas()
        center_layout.addWidget(self.preview_canvas)
        splitter.addWidget(center_wrap)

        # ---- Right Pane: Calibration & Blending ----
        self.calib_panel = CalibrationPanel()
        splitter.addWidget(self.calib_panel)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 5)
        splitter.setStretchFactor(2, 2)
        splitter.setSizes([320, 700, 350])

        # ---- Bottom Bar: Progress + Plain-Text Log ----
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        root_layout.addWidget(self.progress_bar)

        log_header = QHBoxLayout()
        log_header.setContentsMargins(0, 0, 0, 0)
        lbl_log = QLabel("Activity Log")
        lbl_log.setObjectName("SubtleHint")
        self.btn_clear_log = QPushButton("Clear Log")
        self.btn_clear_log.setFixedHeight(24)
        log_header.addWidget(lbl_log)
        log_header.addStretch()
        log_header.addWidget(self.btn_clear_log)
        root_layout.addLayout(log_header)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(96)
        self.log_box.setPlaceholderText("Processing log...")
        root_layout.addWidget(self.log_box)

        # Wire signals
        self.btn_add_files.clicked.connect(self._add_files_dialog)
        self.btn_add_folder.clicked.connect(self._add_folder_dialog)
        self.btn_remove.clicked.connect(self.file_list.remove_selected)
        self.btn_clear.clicked.connect(self.file_list.clear_queue)
        self.btn_browse_out.clicked.connect(self._choose_output_dir)
        self.btn_clear_out.clicked.connect(lambda: self.edit_out_dir.clear())
        self.btn_clear_log.clicked.connect(self.log_box.clear)
        self.btn_start.clicked.connect(self._start_batch)
        self.btn_cancel.clicked.connect(self._cancel_batch)

        self.file_list.filesChanged.connect(self._on_queue_changed)
        self.file_list.currentRowChanged.connect(self._on_selected_row_changed)
        self.combo_format.currentIndexChanged.connect(self._on_format_changed)

        self.preview_canvas.viewOptionsChanged.connect(self._schedule_preview)
        self.calib_panel.calibrationChanged.connect(self._on_calibration_edited)
        self.calib_panel.cameraSelectionChanged.connect(self._on_camera_selection_changed)
        self.calib_panel.settingsChanged.connect(self._on_settings_changed)
        self.calib_panel.autoAlignRequested.connect(self._run_auto_align)
        self.calib_panel.saveDefaultRequested.connect(self._save_default_calibration)
        self.calib_panel.resetRequested.connect(self._reset_calibration)
        self.calib_panel.importPresetRequested.connect(self._import_preset)
        self.calib_panel.exportPresetRequested.connect(self._export_preset)

    def append_log(self, message: str) -> None:
        self.log_box.appendPlainText(message)

    def _active_camera_model(self) -> str:
        sel = self.calib_panel.selected_camera_option()
        if sel == "Auto-Detect":
            return self._detected_camera_model
        return sel

    def _load_calibration_for_current(self) -> None:
        model = self._active_camera_model()
        params = self.store.load(model)
        self.calib_panel.set_calibration(params)
        self.preview_stitcher.set_camera_model(model)
        self.preview_stitcher.set_calibration(params)

    def _on_format_changed(self) -> None:
        is_jpg = self.combo_format.currentData() == "jpg"
        self.spin_quality.setEnabled(is_jpg)

    def _on_queue_changed(self) -> None:
        if self.file_list.count() > 0 and self.file_list.currentRow() < 0:
            self.file_list.setCurrentRow(0)
        elif self.file_list.count() == 0:
            self._current_source_path = None
            self._current_source_bgr = None
            self._cached_equirect = None
            self.preview_canvas.display_bgr(None, "Ready — select a file in the queue to preview.")
        self._update_button_states()

    def _update_button_states(self) -> None:
        running = self.worker is not None and self.worker.isRunning()
        has_files = self.file_list.count() > 0
        has_source = self._current_source_bgr is not None

        self.btn_start.setEnabled(has_files and not running)
        self.btn_cancel.setEnabled(running)
        self.btn_clear.setEnabled(has_files and not running)
        self.btn_remove.setEnabled(has_files and not running)
        self.btn_add_files.setEnabled(not running)
        self.btn_add_folder.setEnabled(not running)
        self.calib_panel.btn_auto_align.setEnabled(has_source and not running)

        if running:
            self.btn_start.setToolTip("Batch stitching is currently running")
        elif has_files:
            self.btn_start.setToolTip("Start stitching all queued files")
        else:
            self.btn_start.setToolTip("Add at least one Gear 360 photo or video first")

    def _on_selected_row_changed(self, row: int) -> None:
        path = self.file_list.path_at(row)
        if path is None:
            return
        self._load_preview_source(path)

    def _load_preview_source(self, path: Path) -> None:
        try:
            if path.suffix.lower() in VIDEO_EXTENSIONS:
                cap = cv2.VideoCapture(str(path))
                ok, frame = cap.read()
                cap.release()
                if not ok or frame is None:
                    raise RuntimeError(f"Unable to read preview frame from {path.name}")
                bgr = frame
            else:
                bgr = load_dual_fisheye_image(path)
        except Exception as exc:
            logger.warning("Preview load failed for %s: %s", path.name, exc)
            self.append_log(f"Preview unavailable for {path.name}.")
            return

        self._current_source_path = path
        self._current_source_bgr = bgr
        h, w = bgr.shape[:2]
        self._detected_camera_model = detect_camera_model(path, w, h)
        if self.calib_panel.selected_camera_option() == "Auto-Detect":
            self._load_calibration_for_current()

        self._cached_equirect = None
        self._cached_equirect_key = None
        self._update_button_states()
        self._render_preview_now()

    def _on_calibration_edited(self, params: CalibrationParams) -> None:
        self.preview_stitcher.set_calibration(params)
        self._cached_equirect = None
        self._schedule_preview()

    def _on_camera_selection_changed(self, _sel: str) -> None:
        self._load_calibration_for_current()
        self._cached_equirect = None
        self._schedule_preview()

    def _on_settings_changed(self) -> None:
        self.preview_stitcher.blend_mode = self.calib_panel.blend_mode()  # type: ignore[assignment]
        self.preview_stitcher.exposure_compensation = self.calib_panel.exposure_compensation()
        self._cached_equirect = None
        self._schedule_preview()

    def _schedule_preview(self) -> None:
        self._preview_timer.start()

    def _render_preview_now(self) -> None:
        if self._current_source_bgr is None:
            return

        src = self._current_source_bgr
        h, w = src.shape[:2]
        model = self._active_camera_model()
        calib = self.calib_panel.get_calibration()
        mode = self.preview_canvas.mode
        overlay = self.preview_canvas.show_overlay_enabled()

        if mode == PreviewCanvas.MODE_SOURCE:
            vis = draw_lens_overlay(src, get_profile(model), calib) if overlay else src
            if vis.shape[1] > 1400:
                scale = 1400.0 / vis.shape[1]
                vis = cv2.resize(vis, (1400, int(round(vis.shape[0] * scale))), interpolation=cv2.INTER_AREA)
            self.preview_canvas.display_bgr(
                vis,
                f"Source: {self._current_source_path.name if self._current_source_path else ''} "
                f"({w}x{h}) | Profile: {model}",
            )
            return

        preview_w, preview_h = 1200, 600
        key = (
            id(src),
            model,
            calib.cache_key(),
            self.calib_panel.blend_mode(),
            self.calib_panel.exposure_compensation(),
        )
        if self._cached_equirect is None or self._cached_equirect_key != key:
            self.preview_stitcher.set_camera_model(model)
            self.preview_stitcher.set_calibration(calib)
            self.preview_stitcher.blend_mode = self.calib_panel.blend_mode()  # type: ignore[assignment]
            self.preview_stitcher.exposure_compensation = self.calib_panel.exposure_compensation()
            self.preview_stitcher.interpolation = "linear"
            self._cached_equirect = self.preview_stitcher.stitch(src, out_width=preview_w, out_height=preview_h)
            self._cached_equirect_key = key

        equi = self._cached_equirect
        if mode == PreviewCanvas.MODE_EQUIRECT:
            vis = draw_seam_overlay(equi, self.preview_stitcher) if overlay else equi
            self.preview_canvas.display_bgr(
                vis,
                f"Equirectangular Preview ({w}x{h} source) | Profile: {model}",
            )
            return

        rect = render_rectilinear_view(
            equi,
            yaw_deg=self.preview_canvas.view_yaw,
            pitch_deg=self.preview_canvas.view_pitch,
            fov_deg=self.preview_canvas.view_fov,
            out_w=900,
            out_h=520,
        )
        self.preview_canvas.display_bgr(
            rect,
            f"360° Interactive | Yaw: {self.preview_canvas.view_yaw:+.0f}°  "
            f"Pitch: {self.preview_canvas.view_pitch:+.0f}°  FOV: {self.preview_canvas.view_fov:.0f}°  "
            f"| Profile: {model}",
        )

    def _run_auto_align(self) -> None:
        if self._current_source_bgr is None:
            return
        model = self._active_camera_model()
        self.preview_stitcher.set_camera_model(model)
        self.preview_stitcher.set_calibration(self.calib_panel.get_calibration())
        self.append_log(f"Running 3D auto-alignment ({model})...")
        res = self.preview_stitcher.find_misalignment(self._current_source_bgr)
        self.append_log(res.message)
        if res.success:
            updated = self.calib_panel.get_calibration()
            updated.yaw2 = res.yaw2
            updated.pitch2 = res.pitch2
            updated.roll2 = res.roll2
            self.calib_panel.set_calibration(updated)
            self._cached_equirect = None
            self._render_preview_now()
        else:
            QMessageBox.information(self, "Auto-Align", res.message)

    def _save_default_calibration(self) -> None:
        model = self._active_camera_model()
        params = self.calib_panel.get_calibration()
        self.store.save(model, params)
        self.append_log(f"Saved default calibration for {model}.")

    def _reset_calibration(self) -> None:
        model = self._active_camera_model()
        defaults = self.store.reset(model)
        self.calib_panel.set_calibration(defaults)
        self._cached_equirect = None
        self._render_preview_now()
        self.append_log(f"Reset calibration for {model} to defaults.")

    def _import_preset(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Calibration Preset", "", "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            params = CalibrationStore.import_preset(path)
            self.calib_panel.set_calibration(params)
            self._cached_equirect = None
            self._render_preview_now()
            self.append_log(f"Imported calibration preset from {Path(path).name}.")
        except Exception as exc:
            logger.warning("Failed to import preset: %s", exc)
            QMessageBox.warning(self, "Import Failed", "Could not read calibration preset file.")

    def _export_preset(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Calibration Preset", "gear360_preset.json", "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            CalibrationStore.export_preset(self.calib_panel.get_calibration(), path)
            self.append_log(f"Exported calibration preset to {Path(path).name}.")
        except Exception as exc:
            logger.warning("Failed to export preset: %s", exc)
            QMessageBox.warning(self, "Export Failed", "Could not save calibration preset file.")

    def _add_files_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Gear 360 Photos or Videos",
            "",
            "Gear 360 Media (*.jpg *.jpeg *.png *.webp *.mp4 *.mov);;All Files (*)",
        )
        if files:
            added = self.file_list.add_paths(files)
            self.append_log(f"Added {added} file(s) to queue.")

    def _add_folder_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder Containing Gear 360 Media")
        if folder:
            added = self.file_list.add_paths([folder])
            self.append_log(f"Added {added} media file(s) from folder.")

    def _choose_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose Output Directory")
        if folder:
            self.edit_out_dir.setText(folder)

    def _start_batch(self) -> None:
        files = self.file_list.file_paths()
        if not files:
            return

        out_text = self.edit_out_dir.text().strip()
        out_dir = Path(out_text) if out_text else None

        for i in range(self.file_list.count()):
            self.file_list.set_row_status(i, "")

        config = BatchJobConfig(
            files=files,
            camera_selection=self.calib_panel.selected_camera_option(),
            calibration=self.calib_panel.get_calibration(),
            blend_mode=self.calib_panel.blend_mode(),
            exposure_compensation=self.calib_panel.exposure_compensation(),
            scale_factor=self.spin_scale.value() / 100.0,
            auto_align_per_item=self.chk_auto_align_batch.isChecked(),
            output_dir=out_dir,
            image_format=str(self.combo_format.currentData()),
            jpeg_quality=self.spin_quality.value(),
            video_crf=self.spin_crf.value(),
        )

        self.progress_bar.setValue(0)
        self.append_log(f"Starting batch ({len(files)} item(s))...")
        self.worker = BatchWorker(config, self)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.log.connect(self.append_log)
        self.worker.itemStarted.connect(lambda idx: self.file_list.set_row_status(idx, "[...]"))
        self.worker.itemFinished.connect(
            lambda idx, ok, status: self.file_list.set_row_status(idx, "[OK]" if ok else f"[{status}]")
        )
        self.worker.batchFinished.connect(self._on_batch_finished)
        self.worker.start()
        self._update_button_states()

    def _cancel_batch(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.append_log("Cancelling batch...")
            self.worker.cancel()
            self.btn_cancel.setEnabled(False)

    def _on_batch_finished(self, succeeded: int, failed: int, cancelled: bool) -> None:
        status = "Batch cancelled" if cancelled else "Batch complete"
        self.append_log(f"{status}: {succeeded} succeeded, {failed} failed.")
        if not cancelled and failed == 0:
            self.progress_bar.setValue(100)
        self._update_button_states()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>Open-source dual-fisheye equirectangular stitcher for Samsung Gear 360 "
            "(2017 SM-R210 &amp; 2016 SM-C200) photos and videos.</p>"
            "<p>Includes multi-band Laplacian blending, 3D RANSAC-Kabsch auto-alignment, "
            "interactive 360° preview, GPano XMP &amp; GSpherical MP4 metadata.</p>"
            f"<p>License: GNU GPL v3.0<br>Project: {APP_URL}</p>",
        )

    def closeEvent(self, event) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(5000)
        super().closeEvent(event)
