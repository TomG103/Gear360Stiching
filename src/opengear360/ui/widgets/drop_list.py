"""Drag-and-drop media queue widget with deduplication and keyboard removal."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem

from opengear360.cli import SUPPORTED_EXTENSIONS, VIDEO_EXTENSIONS


class DropListWidget(QListWidget):
    """Accessible drag-and-drop queue for Gear 360 photos and videos."""

    filesChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAlternatingRowColors(False)
        self._paths: list[Path] = []
        self._seen: set[Path] = set()

    def add_paths(self, raw_paths: Iterable[str | Path]) -> int:
        """Add files or directories recursively, deduplicated. Returns added count."""
        added = 0
        for raw in raw_paths:
            path = Path(raw)
            if path.is_dir():
                for child in sorted(path.rglob("*")):
                    if child.is_file() and child.suffix.lower() in SUPPORTED_EXTENSIONS:
                        if self._append_single(child):
                            added += 1
            elif path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
                if self._append_single(path):
                    added += 1
        if added > 0:
            self.filesChanged.emit()
        return added

    def _append_single(self, path: Path) -> bool:
        resolved = path.resolve()
        if resolved in self._seen:
            return False
        self._seen.add(resolved)
        self._paths.append(path)
        tag = "[VIDEO]" if path.suffix.lower() in VIDEO_EXTENSIONS else "[PHOTO]"
        item = QListWidgetItem(f"{tag}  {path.name}")
        item.setData(Qt.ItemDataRole.UserRole, str(path))
        item.setToolTip(str(path))
        self.addItem(item)
        return True

    def file_paths(self) -> list[Path]:
        """Return ordered list of queued Paths."""
        return [Path(self.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.count())]

    def path_at(self, row: int) -> Path | None:
        if 0 <= row < self.count():
            return Path(self.item(row).data(Qt.ItemDataRole.UserRole))
        return None

    def set_row_status(self, row: int, status: str) -> None:
        if not (0 <= row < self.count()):
            return
        item = self.item(row)
        path = Path(item.data(Qt.ItemDataRole.UserRole))
        tag = "[VIDEO]" if path.suffix.lower() in VIDEO_EXTENSIONS else "[PHOTO]"
        prefix = f"{status} " if status else ""
        item.setText(f"{prefix}{tag}  {path.name}")

    def remove_selected(self) -> None:
        selected = sorted({self.row(item) for item in self.selectedItems()}, reverse=True)
        if not selected:
            return
        for row in selected:
            item = self.takeItem(row)
            if item is not None:
                p = Path(item.data(Qt.ItemDataRole.UserRole)).resolve()
                self._seen.discard(p)
        self._paths = self.file_paths()
        self.filesChanged.emit()

    def clear_queue(self) -> None:
        self._paths.clear()
        self._seen.clear()
        self.clear()
        self.filesChanged.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_selected()
            event.accept()
            return
        super().keyPressEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            self.add_paths(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)
