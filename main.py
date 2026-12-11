import ctypes
import sys
import threading

import win32com.client
from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
from pynput import keyboard, mouse

from file_router import get_petals
from processors import JobRunner
from shelf_window import ShelfWindow
from wheel_overlay import WheelOverlay

MODIFIER_TO_WHEEL = {
    keyboard.Key.shift: ("Shift", "Convert"),
    keyboard.Key.shift_l: ("Shift", "Convert"),
    keyboard.Key.shift_r: ("Shift", "Convert"),
    keyboard.Key.ctrl: ("Ctrl", "Tools"),
    keyboard.Key.ctrl_l: ("Ctrl", "Tools"),
    keyboard.Key.ctrl_r: ("Ctrl", "Tools"),
    keyboard.Key.alt: ("Alt", "Actions"),
    keyboard.Key.alt_l: ("Alt", "Actions"),
    keyboard.Key.alt_r: ("Alt", "Actions"),
    keyboard.Key.alt_gr: ("Alt", "Actions"),
}


class DragSignalBridge(QObject):
    """Thread-safe bridge from pynput listener threads to the main Qt thread."""

    wheel_triggered = Signal(int, int, str)
    left_released = Signal()
    escape_pressed = Signal()


def get_selected_explorer_paths() -> list[str]:
    """Read selected file paths from the foreground Explorer window or Desktop."""
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        shell = win32com.client.Dispatch("Shell.Application")
        for window in shell.Windows():
            try:
                if int(window.HWND) == hwnd:
                    items = window.Document.SelectedItems()
                    return [item.Path for item in items if getattr(item, "Path", None)]
            except Exception:
                continue
        # Fallback: Desktop folder items if Desktop is focused
        desktop = shell.NameSpace(0)
        if desktop is not None:
            for item in desktop.Items():
                pass
    except Exception:
        pass
    return []


def create_orange_circle_icon(size: int = 64) -> QIcon:
    """Create an orange circle QIcon for the system tray."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#FF7A00"))
    painter.setPen(Qt.PenStyle.NoPen)
    margin = 4
    painter.drawEllipse(margin, margin, size - 2 * margin, size - 2 * margin)
    painter.end()

    return QIcon(pixmap)


class DragDetector:
    """Tracks left-button drag state and modifier key taps via pynput."""

    def __init__(self, bridge: DragSignalBridge) -> None:
        self._bridge = bridge
        self._lock = threading.Lock()
        self._left_down = False
        self._drag_active = False
        self._press_pos = (0, 0)
        self._cursor_pos = (0, 0)
        self._held_modifiers: set[str] = set()

        self._mouse_listener = mouse.Listener(
            on_move=self._on_move,
            on_click=self._on_click,
        )
        self._keyboard_listener = keyboard.Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release,
        )

    def start(self) -> None:
        self._mouse_listener.start()
        self._keyboard_listener.start()

    def stop(self) -> None:
        self._mouse_listener.stop()
        self._keyboard_listener.stop()

    def _on_click(self, x: int, y: int, button: mouse.Button, pressed: bool) -> None:
        if button != mouse.Button.left:
            return
        with self._lock:
            self._cursor_pos = (int(x), int(y))
            if pressed:
                self._left_down = True
                self._drag_active = False
                self._press_pos = self._cursor_pos
            else:
                self._left_down = False
                self._drag_active = False
                self._bridge.left_released.emit()

    def _on_move(self, x: int, y: int) -> None:
        with self._lock:
            pos = (int(x), int(y))
            self._cursor_pos = pos
            if self._left_down and not self._drag_active and pos != self._press_pos:
                self._drag_active = True

    def _on_key_press(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        if key == keyboard.Key.esc:
            self._bridge.escape_pressed.emit()
            return
        mapping = MODIFIER_TO_WHEEL.get(key)
        if mapping is None:
            return
        modifier_name, _ = mapping
        with self._lock:
            if modifier_name in self._held_modifiers:
                return
            self._held_modifiers.add(modifier_name)
            if not (self._left_down and self._drag_active):
                return
            x, y = self._cursor_pos

        self._bridge.wheel_triggered.emit(x, y, modifier_name)

    def _on_key_release(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        mapping = MODIFIER_TO_WHEEL.get(key)
        if mapping is None:
            return
        modifier_name, _ = mapping
        with self._lock:
            self._held_modifiers.discard(modifier_name)


@Slot(int, int, str)
def on_wheel_triggered(x: int, y: int, modifier: str) -> None:
    wheel_map = {"Shift": "Convert", "Ctrl": "Tools", "Alt": "Actions"}
    wheel = wheel_map.get(modifier, "Unknown")
    print(f"Wheel triggered: {wheel} ({modifier}) at ({x}, {y})", flush=True)


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    tray_icon = QSystemTrayIcon(create_orange_circle_icon(), app)
    tray_icon.setToolTip("YummyOrange")

    menu = QMenu()
    show_shelf_action = QAction("Show Shelf", menu)
    quit_action = QAction("Quit", menu)
    quit_action.triggered.connect(app.quit)
    menu.addAction(show_shelf_action)
    menu.addAction(quit_action)

    tray_icon.setContextMenu(menu)
    tray_icon.show()

    overlay = WheelOverlay()
    shelf = ShelfWindow()
    show_shelf_action.triggered.connect(lambda: (shelf.show(), shelf.raise_()))
    job_runner = JobRunner()

    last_drag_paths: list[str] = []

    @Slot(int, int, str)
    def handle_wheel_triggered(x: int, y: int, modifier: str) -> None:
        wheel_map = {"Shift": "Convert", "Ctrl": "Tools", "Alt": "Actions"}
        wheel = wheel_map.get(modifier, "Convert")
        paths = get_selected_explorer_paths()
        if not paths:
            paths = WheelOverlay._extract_paths(QApplication.clipboard().mimeData())
        last_drag_paths.clear()
        last_drag_paths.extend(paths)
        petals = get_petals(wheel, paths)
        print(f"Wheel triggered: {wheel} ({modifier}) at ({x}, {y}) -> {paths} -> {petals}", flush=True)
        overlay.open_at(x, y, wheel, petals)

    @Slot(list, str)
    def handle_action_triggered(paths: list[str], action: str) -> None:
        effective_paths = paths if paths else list(last_drag_paths)
        print(f"Dropped {effective_paths} -> Action: {action}", flush=True)
        if action in ("Float", "Float on Shelf"):
            shelf.add_files(effective_paths)
            return
        job_runner.run(effective_paths, action)

    bridge = DragSignalBridge()
    bridge.wheel_triggered.connect(handle_wheel_triggered)
    bridge.left_released.connect(overlay.handle_left_release)
    bridge.escape_pressed.connect(overlay.close_wheel)
    overlay.action_triggered.connect(handle_action_triggered)

    detector = DragDetector(bridge)
    detector.start()
    app.aboutToQuit.connect(detector.stop)

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
