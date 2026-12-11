import math
from PySide6.QtCore import QMimeData, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

DEFAULT_PETALS: dict[str, list[str]] = {
    "Convert": ["PNG", "JPG", "WEBP", "PDF", "MP4", "MP3", "ZIP", "SVG"],
    "Tools": ["Resize", "Crop", "Compress", "Rotate", "Trim", "Merge"],
    "Actions": ["Share", "Copy", "Rename", "Move", "Archive", "Trash"],
}


class WheelOverlay(QWidget):
    """Frameless, translucent radial wheel overlay centered at the cursor."""

    action_triggered = Signal(list, str)

    OUTER_RADIUS = 170
    INNER_RADIUS = 48
    TEXT_RADIUS = 108
    PETAL_GAP_DEG = 2.5
    PADDING = 16

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        size = (self.OUTER_RADIUS + self.PADDING) * 2
        self.setFixedSize(size, size)

        self._wheel_name = "Convert"
        self._items: list[str] = DEFAULT_PETALS["Convert"]
        self._active_index = -1
        self._dropped_via_ole = False

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(16)
        self._poll_timer.timeout.connect(self._poll_cursor)

    def open_at(
        self, x: int, y: int, wheel_name: str, items: list[str] | None = None
    ) -> None:
        """Position the wheel centered at (x, y) and show it."""
        self._wheel_name = wheel_name
        self._items = items if items else DEFAULT_PETALS.get(wheel_name, DEFAULT_PETALS["Convert"])
        self._active_index = -1
        self._dropped_via_ole = False

        self.move(x - self.width() // 2, y - self.height() // 2)
        self.show()
        self.raise_()
        self._update_hover_from_global(QCursor.pos())
        self._poll_timer.start()

    def close_wheel(self) -> None:
        """Hide the wheel and stop cursor polling."""
        if self._poll_timer.isActive():
            self._poll_timer.stop()
        if self.isVisible():
            self.hide()
        self._active_index = -1

    def _poll_cursor(self) -> None:
        if not self.isVisible():
            self._poll_timer.stop()
            return
        self._update_hover_from_global(QCursor.pos())

    def _update_hover_from_global(self, global_pos: QPoint) -> None:
        center = self.mapToGlobal(QPoint(self.width() // 2, self.height() // 2))
        dx = global_pos.x() - center.x()
        dy = global_pos.y() - center.y()
        dist = math.hypot(dx, dy)

        if dist < self.INNER_RADIUS or dist > self.OUTER_RADIUS or not self._items:
            new_index = -1
        else:
            # Clockwise angle starting from 12 o'clock (0 deg = top)
            angle = (math.degrees(math.atan2(dx, -dy)) + 360.0) % 360.0
            step = 360.0 / len(self._items)
            new_index = int(angle // step) % len(self._items)

        if new_index != self._active_index:
            self._active_index = new_index
            self.update()

    def mouseMoveEvent(self, event) -> None:
        self._update_hover_from_global(event.globalPosition().toPoint())
        super().mouseMoveEvent(event)

    def dragEnterEvent(self, event) -> None:
        self._update_hover_from_global(self.mapToGlobal(event.position().toPoint()))
        event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        self._update_hover_from_global(self.mapToGlobal(event.position().toPoint()))
        event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self._update_hover_from_global(self.mapToGlobal(event.position().toPoint()))
        event.acceptProposedAction()
        self._dropped_via_ole = True
        paths = self._extract_paths(event.mimeData())
        action = self._current_action()
        self.close_wheel()
        if action:
            self.action_triggered.emit(paths, action)

    def handle_left_release(self) -> None:
        """Handle global left-button release, including Windows OLE drag fallback."""
        if not self.isVisible():
            return
        # Give Qt's dropEvent a brief window to fire first if OLE delivered it.
        QTimer.singleShot(40, self._finalize_left_release)

    def _finalize_left_release(self) -> None:
        if not self.isVisible() or self._dropped_via_ole:
            return
        action = self._current_action()
        paths = self._extract_paths(QApplication.clipboard().mimeData()) if action else []
        self.close_wheel()
        if action:
            self.action_triggered.emit(paths, action)

    def _current_action(self) -> str | None:
        if 0 <= self._active_index < len(self._items):
            return self._items[self._active_index]
        return None

    @staticmethod
    def _extract_paths(mime: QMimeData | None) -> list[str]:
        if mime is None:
            return []
        paths: list[str] = []
        if mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    paths.append(url.toLocalFile())
                else:
                    text = url.toString().strip()
                    if text:
                        paths.append(text)
        elif mime.hasText():
            text = mime.text().strip()
            if text:
                paths.append(text)
        return paths

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_wheel()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        count = len(self._items)
        if count == 0:
            return

        step = 360.0 / count
        outer_rect = QRectF(
            cx - self.OUTER_RADIUS,
            cy - self.OUTER_RADIUS,
            self.OUTER_RADIUS * 2,
            self.OUTER_RADIUS * 2,
        )
        inner_rect = QRectF(
            cx - self.INNER_RADIUS,
            cy - self.INNER_RADIUS,
            self.INNER_RADIUS * 2,
            self.INNER_RADIUS * 2,
        )

        label_font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        painter.setFont(label_font)

        for i, label in enumerate(self._items):
            # Qt arc angles: 0 deg = 3 o'clock, positive = counter-clockwise.
            # Convert our clockwise-from-top index to Qt's angle system.
            cw_start = i * step + self.PETAL_GAP_DEG / 2.0
            cw_span = step - self.PETAL_GAP_DEG
            qt_start = 90.0 - cw_start
            qt_span = -cw_span

            path = QPainterPath()
            start_rad = math.radians(qt_start)
            path.moveTo(
                cx + self.INNER_RADIUS * math.cos(start_rad),
                cy - self.INNER_RADIUS * math.sin(start_rad),
            )
            path.arcTo(outer_rect, qt_start, qt_span)
            path.arcTo(inner_rect, qt_start + qt_span, -qt_span)
            path.closeSubpath()

            is_active = i == self._active_index
            if is_active:
                painter.setBrush(QColor(255, 122, 0, 235))
                painter.setPen(QPen(QColor(255, 175, 90, 255), 1.5))
            else:
                painter.setBrush(QColor(22, 22, 26, 220))
                painter.setPen(QPen(QColor(255, 255, 255, 28), 1.0))

            painter.drawPath(path)

            # Draw horizontal petal label at TEXT_RADIUS sized to wedge width
            mid_cw = i * step + step / 2.0
            mid_rad = math.radians(90.0 - mid_cw)
            lx = cx + self.TEXT_RADIUS * math.cos(mid_rad)
            ly = cy - self.TEXT_RADIUS * math.sin(mid_rad)
            wedge_w = max(56.0, min(92.0, 2.0 * self.TEXT_RADIUS * math.sin(math.radians(step / 2.0)) * 0.92))
            text_rect = QRectF(lx - wedge_w / 2.0, ly - 18.0, wedge_w, 36.0)

            painter.setPen(
                QColor(255, 255, 255, 255) if is_active else QColor(235, 235, 240, 225)
            )
            painter.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                label,
            )

        # Inner deadzone circle
        painter.setBrush(QColor(18, 18, 22, 238))
        painter.setPen(QPen(QColor(255, 122, 0, 180), 1.5))
        painter.drawEllipse(inner_rect)

        center_font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        painter.setFont(center_font)
        painter.setPen(QColor(255, 140, 40, 240))
        painter.drawText(inner_rect, Qt.AlignmentFlag.AlignCenter, self._wheel_name)
