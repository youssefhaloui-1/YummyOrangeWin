from pathlib import Path

from PySide6.QtCore import QFileInfo, QMimeData, QSize, Qt, QUrl
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileIconProvider,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class ShelfListWidget(QListWidget):
    """List widget that allows dragging file cards out to other apps/browsers."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setIconSize(QSize(28, 28))
        self.setSpacing(4)
        self.setStyleSheet(
            """
            QListWidget {
                background: rgba(24, 24, 28, 220);
                border: 1px solid rgba(255, 255, 255, 24);
                border-radius: 8px;
                color: #F5F5F7;
                padding: 4px;
            }
            QListWidget::item {
                background: rgba(255, 255, 255, 10);
                border-radius: 6px;
                padding: 6px;
            }
            QListWidget::item:selected {
                background: rgba(255, 122, 0, 180);
                color: #FFFFFF;
            }
            """
        )

    def mimeData(self, items: list[QListWidgetItem]) -> QMimeData:
        mime = QMimeData()
        urls = []
        for item in items:
            path = item.data(Qt.ItemDataRole.UserRole)
            if path:
                urls.append(QUrl.fromLocalFile(path))
        mime.setUrls(urls)
        return mime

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
            parent = self.parent()
            if isinstance(parent, ShelfWindow):
                parent.add_files(paths)
            event.acceptProposedAction()
        else:
            super().dropEvent(event)


class ShelfWindow(QWidget):
    """Sleek, always-on-top floating shelf holding file cards."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("YummyOrange Shelf")
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
        )
        self.resize(300, 360)
        self.setStyleSheet("background-color: #16161A; color: #F5F5F7;")

        self._icon_provider = QFileIconProvider()
        self._paths: set[str] = set()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Floating Shelf")
        title.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        title.setStyleSheet("color: #FF7A00;")
        header.addWidget(title)
        header.addStretch()

        clear_btn = QPushButton("Clear")
        clear_btn.setStyleSheet(
            "QPushButton { background: #2A2A30; border: none; border-radius: 5px; padding: 4px 10px; color: #EAEAEF; }"
            "QPushButton:hover { background: #3A3A42; }"
        )
        clear_btn.clicked.connect(self.clear_files)
        header.addWidget(clear_btn)
        layout.addLayout(header)

        self._list = ShelfListWidget(self)
        layout.addWidget(self._list)

    def add_files(self, paths: list[str]) -> None:
        for raw in paths:
            p = Path(raw)
            if not p.exists() or raw in self._paths:
                continue
            self._paths.add(raw)
            item = QListWidgetItem(self._icon_provider.icon(QFileInfo(str(p))), p.name)
            item.setData(Qt.ItemDataRole.UserRole, str(p))
            item.setToolTip(str(p))
            self._list.addItem(item)

        self.show()
        self.raise_()

    def clear_files(self) -> None:
        self._paths.clear()
        self._list.clear()
