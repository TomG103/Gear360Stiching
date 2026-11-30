"""Cross-platform dark studio QPalette, QSS theme, and SectionCard widget."""

from __future__ import annotations

from pathlib import Path
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout


def _ui_icon_url(filename: str) -> str:
    """Resolve an assets/icons/ui PNG icon path as a POSIX string for QSS url()."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "icons" / "ui" / filename)
    pkg_root = Path(__file__).resolve().parents[3]
    candidates.append(pkg_root / "assets" / "icons" / "ui" / filename)
    for p in candidates:
        if p.is_file():
            return p.as_posix()
    return ""


def build_dark_palette() -> QPalette:
    """Build a complete dark QPalette across Active, Inactive, and Disabled roles."""
    palette = QPalette()

    bg_window = QColor("#0f172a")
    bg_base = QColor("#0b1220")
    bg_alt = QColor("#151f32")
    bg_button = QColor("#1e293b")
    bg_tooltip = QColor("#1e293b")
    fg_text = QColor("#e2e8f0")
    fg_muted = QColor("#64748b")
    accent = QColor("#0d9488")
    accent_text = QColor("#ffffff")
    link = QColor("#5eead4")

    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        palette.setColor(group, QPalette.ColorRole.Window, bg_window)
        palette.setColor(group, QPalette.ColorRole.WindowText, fg_text)
        palette.setColor(group, QPalette.ColorRole.Base, bg_base)
        palette.setColor(group, QPalette.ColorRole.AlternateBase, bg_alt)
        palette.setColor(group, QPalette.ColorRole.ToolTipBase, bg_tooltip)
        palette.setColor(group, QPalette.ColorRole.ToolTipText, fg_text)
        palette.setColor(group, QPalette.ColorRole.Text, fg_text)
        palette.setColor(group, QPalette.ColorRole.Button, bg_button)
        palette.setColor(group, QPalette.ColorRole.ButtonText, fg_text)
        palette.setColor(group, QPalette.ColorRole.BrightText, accent_text)
        palette.setColor(group, QPalette.ColorRole.Link, link)
        palette.setColor(group, QPalette.ColorRole.Highlight, accent)
        palette.setColor(group, QPalette.ColorRole.HighlightedText, accent_text)
        palette.setColor(group, QPalette.ColorRole.PlaceholderText, fg_muted)

    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Window, bg_window)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, fg_muted)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, QColor("#0d1526"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, fg_muted)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, QColor("#131c2e"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, fg_muted)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight, QColor("#134e4a"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.HighlightedText, fg_muted)
    return palette


def build_stylesheet() -> str:
    """Build cross-platform Qt6 stylesheet with bundled PNG indicator icons."""
    check_url = _ui_icon_url("check.png")
    down_url = _ui_icon_url("chevron_down.png")
    up_url = _ui_icon_url("chevron_up.png")

    check_rule = f'image: url("{check_url}");' if check_url else ""
    down_rule = f'image: url("{down_url}"); width: 12px; height: 12px;' if down_url else ""
    up_rule = f'image: url("{up_url}"); width: 10px; height: 10px;' if up_url else ""
    spin_down_rule = f'image: url("{down_url}"); width: 10px; height: 10px;' if down_url else ""

    return f"""
QMainWindow, QDialog {{
    background-color: #0f172a;
    color: #e2e8f0;
}}

QWidget {{
    color: #e2e8f0;
    font-family: "Inter", "Segoe UI", "Noto Sans", "Helvetica Neue", sans-serif;
    font-size: 13px;
}}

QWidget#ScrollContent {{
    background-color: #0f172a;
}}

QScrollArea {{
    border: none;
    background-color: #0f172a;
}}

QScrollArea > QWidget > QWidget {{
    background-color: #0f172a;
}}

QScrollBar:vertical {{
    background: #0b1220;
    width: 8px;
    margin: 2px 0 2px 0;
    border-radius: 4px;
}}

QScrollBar::handle:vertical {{
    background: #334155;
    min-height: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: #475569;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}

QScrollBar:horizontal {{
    background: #0b1220;
    height: 8px;
    margin: 0 2px 0 2px;
    border-radius: 4px;
}}

QScrollBar::handle:horizontal {{
    background: #334155;
    min-width: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:horizontal:hover {{
    background: #475569;
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
    width: 0px;
}}

QMenuBar {{
    background-color: #111c33;
    border-bottom: 1px solid #1e293b;
    padding: 3px 8px;
}}

QMenuBar::item {{
    padding: 5px 10px;
    border-radius: 4px;
    background: transparent;
}}

QMenuBar::item:selected {{
    background-color: #1e293b;
}}

QMenu {{
    background-color: #151f32;
    border: 1px solid #334155;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 22px;
    border-radius: 4px;
}}

QMenu::item:selected {{
    background-color: #0d9488;
    color: #ffffff;
}}

QFrame#SectionCard {{
    background-color: #151f32;
    border: 1px solid #26354d;
    border-radius: 8px;
}}

QLabel#SectionTitle {{
    color: #5eead4;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
    background: transparent;
}}

QFrame#SectionDivider {{
    background-color: #24334a;
    border: none;
    max-height: 1px;
    min-height: 1px;
}}

QLabel#PreviewStatus {{
    background-color: #151f32;
    border: 1px solid #26354d;
    border-radius: 6px;
    padding: 6px 10px;
    color: #94a3b8;
    font-size: 12px;
}}

QLabel#SubtleHint {{
    color: #94a3b8;
    font-size: 12px;
    background: transparent;
}}

QListWidget, QPlainTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: #0b1220;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 20px;
    selection-background-color: #0d9488;
    selection-color: #ffffff;
}}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    min-height: 22px;
}}

QListWidget:focus, QPlainTextEdit:focus, QLineEdit:focus,
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid #2dd4bf;
}}

QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background-color: #0d1526;
    color: #64748b;
    border-color: #1e293b;
}}

QListWidget::item {{
    padding: 6px 8px;
    border-radius: 4px;
}}

QListWidget::item:selected {{
    background-color: #115e59;
    color: #f8fafc;
}}

QComboBox {{
    padding-right: 26px;
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 24px;
    border-left: 1px solid #26354d;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
    background-color: #162236;
}}

QComboBox::down-arrow {{
    {down_rule}
}}

QComboBox QAbstractItemView {{
    background-color: #151f32;
    color: #e2e8f0;
    border: 1px solid #334155;
    selection-background-color: #0d9488;
    selection-color: #ffffff;
    outline: 0;
}}

QSpinBox, QDoubleSpinBox {{
    padding-right: 22px;
}}

QSpinBox::up-button, QDoubleSpinBox::up-button {{
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 20px;
    border-left: 1px solid #26354d;
    border-bottom: 1px solid #26354d;
    border-top-right-radius: 6px;
    background-color: #162236;
}}

QSpinBox::down-button, QDoubleSpinBox::down-button {{
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 20px;
    border-left: 1px solid #26354d;
    border-bottom-right-radius: 6px;
    background-color: #162236;
}}

QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background-color: #24344d;
}}

QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    {up_rule}
}}

QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    {spin_down_rule}
}}

QCheckBox {{
    spacing: 8px;
    background: transparent;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #475569;
    background-color: #0b1220;
}}

QCheckBox::indicator:hover {{
    border-color: #2dd4bf;
}}

QCheckBox::indicator:checked {{
    background-color: #0d9488;
    border-color: #14b8a6;
    {check_rule}
}}

QPushButton {{
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
    min-height: 20px;
}}

QPushButton:hover:enabled {{
    background-color: #283548;
    border-color: #475569;
}}

QPushButton:pressed:enabled {{
    background-color: #0f172a;
}}

QPushButton:disabled {{
    background-color: #131c2e;
    color: #64748b;
    border-color: #1e293b;
}}

QPushButton#PrimaryButton {{
    background-color: #0d9488;
    border-color: #14b8a6;
    color: #ffffff;
    font-weight: 600;
}}

QPushButton#PrimaryButton:hover:enabled {{
    background-color: #0f766e;
}}

QPushButton#PrimaryButton:disabled {{
    background-color: #134e4a;
    color: #94a3b8;
    border-color: #115e59;
}}

QPushButton#DangerButton {{
    background-color: #991b1b;
    border-color: #dc2626;
    color: #ffffff;
    font-weight: 600;
}}

QPushButton#DangerButton:hover:enabled {{
    background-color: #b91c1c;
}}

QPushButton#DangerButton:disabled {{
    background-color: #451a1a;
    color: #94a3b8;
    border-color: #7f1d1d;
}}

QPushButton:checked {{
    background-color: #115e59;
    border-color: #2dd4bf;
    color: #f0fdfa;
}}

QSlider::groove:horizontal {{
    height: 6px;
    background: #0b1220;
    border: 1px solid #334155;
    border-radius: 3px;
}}

QSlider::sub-page:horizontal {{
    background: #14b8a6;
    border-radius: 3px;
}}

QSlider::handle:horizontal {{
    background: #f8fafc;
    border: 2px solid #14b8a6;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 8px;
}}

QProgressBar {{
    background-color: #0b1220;
    border: 1px solid #334155;
    border-radius: 6px;
    text-align: center;
    height: 18px;
    font-size: 12px;
    font-weight: 600;
}}

QProgressBar::chunk {{
    background-color: #0d9488;
    border-radius: 5px;
}}

QSplitter::handle {{
    background-color: #1e293b;
    width: 4px;
    margin: 4px 2px;
    border-radius: 2px;
}}

QSplitter::handle:hover {{
    background-color: #2dd4bf;
}}
"""


DARK_STYLESHEET = build_stylesheet()


def apply_dark_theme(app: QApplication) -> None:
    """Apply Fusion style, dark QPalette, and cross-platform QSS to QApplication."""
    app.setStyle("Fusion")
    app.setPalette(build_dark_palette())
    app.setStyleSheet(build_stylesheet())


class SectionCard(QFrame):
    """Consistent cross-platform titled card container (replaces QGroupBox)."""

    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SectionCard")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 12)
        outer.setSpacing(8)

        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("SectionTitle")
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        outer.addWidget(self.title_label)

        divider = QFrame()
        divider.setObjectName("SectionDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        outer.addWidget(divider)

        self.body_layout = QVBoxLayout()
        self.body_layout.setContentsMargins(0, 2, 0, 0)
        self.body_layout.setSpacing(8)
        outer.addLayout(self.body_layout)
