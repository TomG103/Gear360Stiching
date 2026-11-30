"""Calibration and stitching parameters control panel."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from opengear360.core.calibration import CalibrationParams
from opengear360.core.camera_profiles import PROFILES
from opengear360.ui.theme import SectionCard


class _SliderSpinRow(QWidget):
    """Synchronized horizontal QSlider + QDoubleSpinBox row."""

    valueChanged = Signal(float)

    def __init__(
        self,
        minimum: float,
        maximum: float,
        step: float,
        decimals: int = 2,
        suffix: str = "",
        scale: int = 100,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._scale = scale
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(int(round(minimum * scale)), int(round(maximum * scale)))
        self.slider.setSingleStep(max(1, int(round(step * scale))))
        self.slider.setMinimumWidth(80)

        self.spin = QDoubleSpinBox()
        self.spin.setRange(minimum, maximum)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(decimals)
        if suffix:
            self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(82)

        layout.addWidget(self.slider, stretch=1)
        layout.addWidget(self.spin)

        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)

    def _from_slider(self, raw: int) -> None:
        val = raw / float(self._scale)
        self.spin.blockSignals(True)
        self.spin.setValue(val)
        self.spin.blockSignals(False)
        self.valueChanged.emit(val)

    def _from_spin(self, val: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(int(round(val * self._scale)))
        self.slider.blockSignals(False)
        self.valueChanged.emit(float(val))

    def value(self) -> float:
        return float(self.spin.value())

    def setValue(self, val: float) -> None:
        self.spin.blockSignals(True)
        self.slider.blockSignals(True)
        self.spin.setValue(val)
        self.slider.setValue(int(round(val * self._scale)))
        self.spin.blockSignals(False)
        self.slider.blockSignals(False)


def _new_form() -> QFormLayout:
    form = QFormLayout()
    form.setContentsMargins(0, 0, 0, 0)
    form.setHorizontalSpacing(10)
    form.setVerticalSpacing(8)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return form


class CalibrationPanel(QWidget):
    """Right-hand panel for camera selection, auto-align, lens/horizon sliders, and presets."""

    calibrationChanged = Signal(object)  # CalibrationParams
    cameraSelectionChanged = Signal(str)
    settingsChanged = Signal()
    autoAlignRequested = Signal()
    saveDefaultRequested = Signal()
    resetRequested = Signal()
    importPresetRequested = Signal()
    exportPresetRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(330)
        self.setMaximumWidth(420)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        container = QWidget()
        container.setObjectName("ScrollContent")
        scroll.setWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(2, 0, 8, 2)
        layout.setSpacing(10)

        # Camera Profile & Auto-Align
        cam_card = SectionCard("Camera & Alignment")
        cam_form = _new_form()
        self.camera_combo = QComboBox()
        self.camera_combo.setMinimumWidth(0)
        self.camera_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.camera_combo.addItem("Auto-Detect")
        for name in PROFILES:
            self.camera_combo.addItem(name)
        self.camera_combo.setToolTip("Choose camera lens profile or detect automatically from EXIF/resolution")
        lbl_cam = QLabel("&Profile:")
        lbl_cam.setBuddy(self.camera_combo)
        cam_form.addRow(lbl_cam, self.camera_combo)
        cam_card.body_layout.addLayout(cam_form)

        self.btn_auto_align = QPushButton("&Auto-Align Selected Photo")
        self.btn_auto_align.setObjectName("PrimaryButton")
        self.btn_auto_align.setMinimumHeight(32)
        self.btn_auto_align.setToolTip("Estimate 3D Lens-2 alignment (yaw, pitch, roll) from seam overlap features")
        cam_card.body_layout.addWidget(self.btn_auto_align)
        layout.addWidget(cam_card)

        # Back Lens Alignment
        lens_card = SectionCard("Back Lens Alignment")
        lens_form = _new_form()
        self.sld_yaw2 = _SliderSpinRow(-20.0, 20.0, 0.1, 2, "°", scale=100)
        self.sld_pitch2 = _SliderSpinRow(-20.0, 20.0, 0.1, 2, "°", scale=100)
        self.sld_roll2 = _SliderSpinRow(-20.0, 20.0, 0.1, 2, "°", scale=100)
        lens_form.addRow("Yaw 2:", self.sld_yaw2)
        lens_form.addRow("Pitch 2:", self.sld_pitch2)
        lens_form.addRow("Roll 2:", self.sld_roll2)
        lens_card.body_layout.addLayout(lens_form)
        layout.addWidget(lens_card)

        # Horizon Leveling
        horizon_card = SectionCard("Horizon Leveling")
        horizon_form = _new_form()
        self.sld_hyaw = _SliderSpinRow(-180.0, 180.0, 0.5, 1, "°", scale=10)
        self.sld_hpitch = _SliderSpinRow(-90.0, 90.0, 0.5, 1, "°", scale=10)
        self.sld_hroll = _SliderSpinRow(-90.0, 90.0, 0.5, 1, "°", scale=10)
        horizon_form.addRow("Pan:", self.sld_hyaw)
        horizon_form.addRow("Tilt:", self.sld_hpitch)
        horizon_form.addRow("Roll:", self.sld_hroll)
        horizon_card.body_layout.addLayout(horizon_form)
        layout.addWidget(horizon_card)

        # Collapsible Optical Geometry
        self.btn_toggle_optics = QPushButton("▸ Advanced Optical Geometry")
        self.btn_toggle_optics.setCheckable(True)
        self.btn_toggle_optics.setMinimumHeight(30)
        layout.addWidget(self.btn_toggle_optics)

        self.optics_card = SectionCard("Optical Geometry")
        self.optics_card.setVisible(False)
        opt_form = _new_form()
        self.sld_fov = _SliderSpinRow(175.0, 220.0, 0.5, 1, "°", scale=10)
        self.sld_radius = _SliderSpinRow(0.85, 1.15, 0.002, 3, "x", scale=1000)
        self.sld_k1 = _SliderSpinRow(-0.25, 0.25, 0.005, 3, "", scale=1000)
        self.sld_cx1 = _SliderSpinRow(-0.10, 0.10, 0.002, 3, "", scale=1000)
        self.sld_cy1 = _SliderSpinRow(-0.10, 0.10, 0.002, 3, "", scale=1000)
        self.sld_cx2 = _SliderSpinRow(-0.10, 0.10, 0.002, 3, "", scale=1000)
        self.sld_cy2 = _SliderSpinRow(-0.10, 0.10, 0.002, 3, "", scale=1000)
        opt_form.addRow("FOV:", self.sld_fov)
        opt_form.addRow("Radius:", self.sld_radius)
        opt_form.addRow("Distortion k1:", self.sld_k1)
        opt_form.addRow("Lens 1 X:", self.sld_cx1)
        opt_form.addRow("Lens 1 Y:", self.sld_cy1)
        opt_form.addRow("Lens 2 X:", self.sld_cx2)
        opt_form.addRow("Lens 2 Y:", self.sld_cy2)
        self.optics_card.body_layout.addLayout(opt_form)
        layout.addWidget(self.optics_card)

        # Blending & Color
        blend_card = SectionCard("Blending & Color")
        blend_form = _new_form()
        self.blend_combo = QComboBox()
        self.blend_combo.setMinimumWidth(0)
        self.blend_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.blend_combo.addItem("Multi-Band (Seamless)", "multiband")
        self.blend_combo.addItem("Smooth Feather (Fast)", "feather")
        self.blend_combo.setToolTip("Multi-band Laplacian removes seam ghosts; feather is faster for video")
        blend_form.addRow("Blend:", self.blend_combo)
        blend_card.body_layout.addLayout(blend_form)

        self.chk_exposure = QCheckBox("Auto exposure && color balance")
        self.chk_exposure.setChecked(True)
        self.chk_exposure.setToolTip("Automatically match brightness and white balance across front and back lenses")
        blend_card.body_layout.addWidget(self.chk_exposure)
        layout.addWidget(blend_card)

        # Calibration Presets
        preset_card = SectionCard("Calibration Presets")
        preset_grid = QGridLayout()
        preset_grid.setContentsMargins(0, 0, 0, 0)
        preset_grid.setSpacing(6)
        self.btn_save = QPushButton("Save &Default")
        self.btn_reset = QPushButton("&Reset")
        self.btn_import = QPushButton("Import...")
        self.btn_export = QPushButton("Export...")
        self.btn_save.setToolTip("Save current calibration as default for this camera profile")
        self.btn_reset.setToolTip("Reset all alignment and optical sliders to factory defaults")
        preset_grid.addWidget(self.btn_save, 0, 0)
        preset_grid.addWidget(self.btn_reset, 0, 1)
        preset_grid.addWidget(self.btn_import, 1, 0)
        preset_grid.addWidget(self.btn_export, 1, 1)
        preset_card.body_layout.addLayout(preset_grid)
        layout.addWidget(preset_card)

        layout.addStretch()

        self._all_sliders = [
            self.sld_yaw2,
            self.sld_pitch2,
            self.sld_roll2,
            self.sld_hyaw,
            self.sld_hpitch,
            self.sld_hroll,
            self.sld_fov,
            self.sld_radius,
            self.sld_k1,
            self.sld_cx1,
            self.sld_cy1,
            self.sld_cx2,
            self.sld_cy2,
        ]
        for sld in self._all_sliders:
            sld.valueChanged.connect(self._emit_calibration)

        self.camera_combo.currentTextChanged.connect(self.cameraSelectionChanged.emit)
        self.blend_combo.currentIndexChanged.connect(self.settingsChanged.emit)
        self.chk_exposure.toggled.connect(self.settingsChanged.emit)
        self.btn_auto_align.clicked.connect(self.autoAlignRequested.emit)
        self.btn_save.clicked.connect(self.saveDefaultRequested.emit)
        self.btn_reset.clicked.connect(self.resetRequested.emit)
        self.btn_import.clicked.connect(self.importPresetRequested.emit)
        self.btn_export.clicked.connect(self.exportPresetRequested.emit)
        self.btn_toggle_optics.toggled.connect(self._toggle_optics)

        self.set_calibration(CalibrationParams())

    def _toggle_optics(self, checked: bool) -> None:
        self.optics_card.setVisible(checked)
        self.btn_toggle_optics.setText(
            "▾ Advanced Optical Geometry" if checked else "▸ Advanced Optical Geometry"
        )

    def _emit_calibration(self, _val: float) -> None:
        self.calibrationChanged.emit(self.get_calibration())

    def get_calibration(self) -> CalibrationParams:
        return CalibrationParams(
            yaw2=self.sld_yaw2.value(),
            pitch2=self.sld_pitch2.value(),
            roll2=self.sld_roll2.value(),
            fov_deg=self.sld_fov.value(),
            radius_scale=self.sld_radius.value(),
            k1=self.sld_k1.value(),
            cx1_offset=self.sld_cx1.value(),
            cy1_offset=self.sld_cy1.value(),
            cx2_offset=self.sld_cx2.value(),
            cy2_offset=self.sld_cy2.value(),
            horizon_yaw=self.sld_hyaw.value(),
            horizon_pitch=self.sld_hpitch.value(),
            horizon_roll=self.sld_hroll.value(),
        ).clamped()

    def set_calibration(self, params: CalibrationParams) -> None:
        c = params.clamped()
        self.sld_yaw2.setValue(c.yaw2)
        self.sld_pitch2.setValue(c.pitch2)
        self.sld_roll2.setValue(c.roll2)
        self.sld_hyaw.setValue(c.horizon_yaw)
        self.sld_hpitch.setValue(c.horizon_pitch)
        self.sld_hroll.setValue(c.horizon_roll)
        self.sld_fov.setValue(c.fov_deg)
        self.sld_radius.setValue(c.radius_scale)
        self.sld_k1.setValue(c.k1)
        self.sld_cx1.setValue(c.cx1_offset)
        self.sld_cy1.setValue(c.cy1_offset)
        self.sld_cx2.setValue(c.cx2_offset)
        self.sld_cy2.setValue(c.cy2_offset)

    def selected_camera_option(self) -> str:
        return self.camera_combo.currentText()

    def blend_mode(self) -> str:
        return str(self.blend_combo.currentData())

    def exposure_compensation(self) -> bool:
        return self.chk_exposure.isChecked()
