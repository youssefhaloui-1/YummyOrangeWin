import math
import re
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import imageio_ffmpeg
import pymupdf
import yt_dlp
from PIL import Image, ImageDraw, ImageFilter
from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from file_router import classify_paths


def unique_output_path(target: Path) -> Path:
    """Return target if unused, otherwise 'name 2.ext', 'name 3.ext', etc."""
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    parent = target.parent
    index = 2
    while True:
        candidate = parent / f"{stem} {index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


class ToastHUD(QWidget):
    """Sleek corner HUD toast notification for job start/finish."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(320)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)

        self._label = QLabel("")
        self._label.setWordWrap(True)
        self._label.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        self._label.setStyleSheet("color: #F5F5F7; background: transparent;")
        layout.addWidget(self._label)

        self._accent = QColor("#FF7A00")
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_message(self, text: str, duration_ms: int = 3000, is_error: bool = False) -> None:
        self._accent = QColor("#FF453A") if is_error else QColor("#FF7A00")
        self._label.setText(text)
        self.adjustSize()

        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(geo.right() - self.width() - 20, geo.bottom() - self.height() - 20)

        self.show()
        self.raise_()
        self._hide_timer.start(duration_ms)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.setBrush(QColor(22, 22, 26, 235))
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        painter.drawRoundedRect(rect, 10, 10)

        painter.setBrush(self._accent)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(6, 8, 4, self.height() - 16, 2, 2)


class PdfOrganizeDialog(QDialog):
    """Lightweight grid popup to reorder, rotate, or delete PDF pages."""

    def __init__(self, pdf_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Organize Pages - {Path(pdf_path).name}")
        self.resize(520, 400)
        self.setStyleSheet("background: #16161A; color: #F5F5F7;")

        layout = QVBoxLayout(self)
        self._list = QListWidget()
        self._list.setViewMode(QListWidget.ViewMode.IconMode)
        self._list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self._list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self._list.setIconSize(QSize(90, 120))
        self._list.setSpacing(8)
        layout.addWidget(self._list)

        with pymupdf.open(pdf_path) as doc:
            for i, page in enumerate(doc):
                pix = page.get_pixmap(dpi=48)
                img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
                item = QListWidgetItem(QIcon(QPixmap.fromImage(img)), f"Page {i + 1}")
                item.setData(Qt.ItemDataRole.UserRole, (i, 0))
                self._list.addItem(item)

        btn_row = QHBoxLayout()
        rot_btn = QPushButton("Rotate 90°")
        rot_btn.clicked.connect(self._rotate_selected)
        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(self._delete_selected)
        btn_row.addWidget(rot_btn)
        btn_row.addWidget(del_btn)
        btn_row.addStretch()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        btn_row.addWidget(buttons)
        layout.addLayout(btn_row)

    def _rotate_selected(self) -> None:
        for item in self._list.selectedItems():
            idx, rot = item.data(Qt.ItemDataRole.UserRole)
            rot = (rot + 90) % 360
            item.setData(Qt.ItemDataRole.UserRole, (idx, rot))
            item.setText(f"Page {idx + 1} ({rot}°)")

    def _delete_selected(self) -> None:
        for item in self._list.selectedItems():
            self._list.takeItem(self._list.row(item))

    def page_plan(self) -> list[tuple[int, int]]:
        return [
            self._list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self._list.count())
        ]


class TrimDialog(QDialog):
    """Lightweight timeline popup with start/end percentage sliders."""

    def __init__(self, filename: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Trim - {filename}")
        self.resize(360, 160)
        self.setStyleSheet("background: #16161A; color: #F5F5F7;")

        layout = QVBoxLayout(self)
        self._start_lbl = QLabel("Start: 0%")
        self._start = QSlider(Qt.Orientation.Horizontal)
        self._start.setRange(0, 95)
        self._start.setValue(0)
        self._start.valueChanged.connect(lambda v: self._start_lbl.setText(f"Start: {v}%"))

        self._end_lbl = QLabel("End: 100%")
        self._end = QSlider(Qt.Orientation.Horizontal)
        self._end.setRange(5, 100)
        self._end.setValue(100)
        self._end.valueChanged.connect(lambda v: self._end_lbl.setText(f"End: {v}%"))

        layout.addWidget(self._start_lbl)
        layout.addWidget(self._start)
        layout.addWidget(self._end_lbl)
        layout.addWidget(self._end)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def range_percent(self) -> tuple[int, int]:
        s = self._start.value()
        e = max(s + 1, self._end.value())
        return s, e


class JobSignals(QObject):
    started = Signal(str)
    finished = Signal(str)
    error = Signal(str)


class ProcessorRunnable(QRunnable):
    """Background worker that executes a single wheel action."""

    def __init__(self, paths: list[str], action: str, signals: JobSignals, params: dict | None = None) -> None:
        super().__init__()
        self.paths = paths
        self.action = action
        self.signals = signals
        self.params = params or {}

    def run(self) -> None:
        if not self.paths:
            self.signals.error.emit(f"No files received for {self.action}")
            return

        self.signals.started.emit(f"Running {self.action} on {len(self.paths)} item(s)...")
        try:
            result_msg = self._execute()
            self.signals.finished.emit(result_msg)
        except Exception as exc:
            self.signals.error.emit(f"{self.action} failed: {exc}")

    def _execute(self) -> str:
        action = self.action

        if action == "Copy Path":
            return "__COPY_PATH__:" + "\n".join(self.paths)
        if action == "Open in Explorer":
            first = Path(self.paths[0])
            if first.exists():
                subprocess.Popen(["explorer", "/select,", str(first)])
            return f"Opened Explorer for {first.name}"
        if action in ("Zip", "ZIP"):
            return self._zip_paths(self.paths)
        if action == "TAR.GZ":
            return self._targz_paths(self.paths)
        if action == "Move to Desktop":
            desktop = Path.home() / "Desktop"
            for raw in self.paths:
                src = Path(raw)
                if src.exists():
                    shutil.move(str(src), str(unique_output_path(desktop / src.name)))
            return f"Moved {len(self.paths)} item(s) to Desktop"

        category = classify_paths(self.paths)
        if category == "url":
            return self._process_url(self.paths[0], action)
        if category == "image":
            return self._process_images(self.paths, action)
        if category == "pdf":
            return self._process_pdfs(self.paths, action)
        if category in ("video", "audio"):
            return self._process_media(self.paths, action, category)
        if category == "document":
            return self._process_documents(self.paths)
        if category == "subtitle":
            return self._process_subtitles(self.paths, action)
        if category == "archive" and action == "Extract":
            return self._extract_archives(self.paths)

        raise ValueError(f"Unsupported action '{action}' for {category}")

    def _zip_paths(self, paths: list[str]) -> str:
        first = Path(paths[0])
        out = unique_output_path(first.parent / f"{first.stem}.zip")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            for raw in paths:
                p = Path(raw)
                if p.is_file():
                    zf.write(p, p.name)
                elif p.is_dir():
                    for child in p.rglob("*"):
                        if child.is_file():
                            zf.write(child, child.relative_to(p.parent))
        return f"Created {out.name}"

    def _targz_paths(self, paths: list[str]) -> str:
        first = Path(paths[0])
        out = unique_output_path(first.parent / f"{first.stem}.tar.gz")
        with tarfile.open(out, "w:gz") as tf:
            for raw in paths:
                p = Path(raw)
                if p.exists():
                    tf.add(p, arcname=p.name)
        return f"Created {out.name}"

    def _extract_archives(self, paths: list[str]) -> str:
        for raw in paths:
            src = Path(raw)
            dest = unique_output_path(src.parent / src.stem)
            dest.mkdir(parents=True, exist_ok=True)
            shutil.unpack_archive(str(src), str(dest))
        return f"Extracted {len(paths)} archive(s)"

    def _process_images(self, paths: list[str], action: str) -> str:
        if action == "PDF" and len(paths) > 1:
            first = Path(paths[0])
            out = unique_output_path(first.with_suffix(".pdf"))
            imgs = [Image.open(p).convert("RGB") for p in paths]
            imgs[0].save(out, save_all=True, append_images=imgs[1:])
            for im in imgs:
                im.close()
            return f"Saved {out.name}"

        if action == "PPTX":
            from pptx import Presentation
            from pptx.util import Inches

            prs = Presentation()
            blank_layout = prs.slide_layouts[6]
            for raw in paths:
                slide = prs.slides.add_slide(blank_layout)
                slide.shapes.add_picture(raw, Inches(0.5), Inches(0.5), width=Inches(9.0))
            first = Path(paths[0])
            out = unique_output_path(first.with_suffix(".pptx"))
            prs.save(str(out))
            return f"Saved {out.name}"

        format_map = {
            "JPG": (".jpg", "JPEG"),
            "PNG": (".png", "PNG"),
            "WebP": (".webp", "WEBP"),
            "AVIF": (".avif", "AVIF"),
            "TIFF": (".tiff", "TIFF"),
            "BMP": (".bmp", "BMP"),
            "GIF": (".gif", "GIF"),
            "ICO": (".ico", "ICO"),
            "PDF": (".pdf", "PDF"),
        }
        last_out = None
        for raw in paths:
            src = Path(raw)
            with Image.open(src) as img:
                if action in format_map:
                    ext, fmt = format_map[action]
                    out = unique_output_path(src.with_suffix(ext))
                    to_save = img.convert("RGB") if fmt in ("JPEG", "PDF", "BMP") else img
                    to_save.save(out, format=fmt)
                    last_out = out
                elif action == "Compress MB":
                    target_bytes = int(self.params.get("target_mb", 1.0) * 1024 * 1024)
                    out = unique_output_path(src.with_suffix(".jpg"))
                    rgb = img.convert("RGB")
                    for q in range(92, 15, -8):
                        rgb.save(out, format="JPEG", optimize=True, quality=q)
                        if out.stat().st_size <= target_bytes:
                            break
                    last_out = out
                elif action == "Resize 50%":
                    out = unique_output_path(src)
                    img.resize((max(1, img.width // 2), max(1, img.height // 2)), Image.Resampling.LANCZOS).save(out)
                    last_out = out
                elif action == "Bg Card":
                    out = unique_output_path(src.with_suffix(".png"))
                    pad = max(40, min(img.width, img.height) // 10)
                    bg = Image.new("RGBA", (img.width + pad * 2, img.height + pad * 2), (255, 122, 0, 255))
                    fg = img.convert("RGBA")
                    mask = Image.new("L", fg.size, 0)
                    ImageDraw.Draw(mask).rounded_rectangle([0, 0, fg.width, fg.height], radius=24, fill=255)
                    shadow = Image.new("RGBA", bg.size, (0, 0, 0, 0))
                    ImageDraw.Draw(shadow).rounded_rectangle(
                        [pad, pad + 8, pad + fg.width, pad + fg.height + 8], radius=24, fill=(0, 0, 0, 120)
                    )
                    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
                    bg = Image.alpha_composite(bg, shadow)
                    bg.paste(fg, (pad, pad), mask)
                    bg.save(out, format="PNG")
                    last_out = out
                elif action == "Strip EXIF":
                    out = unique_output_path(src)
                    clean = Image.new(img.mode, img.size)
                    clean.putdata(list(img.getdata()))
                    clean.save(out)
                    last_out = out
                elif action == "Rotate 90°":
                    out = unique_output_path(src)
                    img.rotate(-90, expand=True).save(out)
                    last_out = out
                elif action == "OCR Text":
                    with pymupdf.open(raw) as doc:
                        text = "\n".join(page.get_text("text") for page in doc)
                    out = unique_output_path(src.with_suffix(".txt"))
                    out.write_text(text, encoding="utf-8")
                    last_out = out
                elif action == "Read QR":
                    import cv2

                    detector = cv2.QRCodeDetector()
                    mat = cv2.imread(raw)
                    data, _, _ = detector.detectAndDecode(mat)
                    if not data:
                        raise ValueError("No QR code detected")
                    return f"__COPY_PATH__:{data}"
                else:
                    raise ValueError(f"Unknown image action: {action}")
        return f"Saved {last_out.name}" if last_out else "Image job complete"

    def _process_pdfs(self, paths: list[str], action: str) -> str:
        if action == "Merge":
            if len(paths) < 2:
                raise ValueError("Select at least 2 PDFs to merge")
            first = Path(paths[0])
            out = unique_output_path(first.with_name(f"{first.stem} merged.pdf"))
            merged = pymupdf.open()
            for raw in paths:
                with pymupdf.open(raw) as doc:
                    merged.insert_pdf(doc)
            merged.save(out)
            merged.close()
            return f"Merged into {out.name}"

        if action == "Organize":
            plan = self.params.get("page_plan", [])
            src = Path(paths[0])
            out = unique_output_path(src)
            with pymupdf.open(src) as doc:
                new_doc = pymupdf.open()
                for idx, rot in plan:
                    new_doc.insert_pdf(doc, from_page=idx, to_page=idx)
                    if rot:
                        new_doc[-1].set_rotation((new_doc[-1].rotation + rot) % 360)
                new_doc.save(out)
                new_doc.close()
            return f"Saved {out.name}"

        last_out = None
        for raw in paths:
            src = Path(raw)
            with pymupdf.open(src) as doc:
                if action in ("PNG", "JPG"):
                    ext = ".png" if action == "PNG" else ".jpg"
                    for idx, page in enumerate(doc, start=1):
                        out = unique_output_path(src.with_name(f"{src.stem} p{idx}{ext}"))
                        page.get_pixmap(dpi=150).save(out)
                        last_out = out
                elif action in ("TXT", "Markdown", "HTML"):
                    ext_map = {"TXT": ".txt", "Markdown": ".md", "HTML": ".html"}
                    mode = "html" if action == "HTML" else "text"
                    out = unique_output_path(src.with_suffix(ext_map[action]))
                    out.write_text("\n\n".join(p.get_text(mode) for p in doc), encoding="utf-8")
                    last_out = out
                elif action == "DOCX":
                    from pdf2docx import Converter

                    out = unique_output_path(src.with_suffix(".docx"))
                    cv = Converter(str(src))
                    cv.convert(str(out))
                    cv.close()
                    last_out = out
                elif action == "Compress":
                    out = unique_output_path(src)
                    doc.save(out, garbage=4, deflate=True)
                    last_out = out
                elif action == "Strip Meta":
                    out = unique_output_path(src)
                    doc.set_metadata({})
                    doc.save(out)
                    last_out = out
                elif action == "Password":
                    pw = self.params.get("password", "")
                    out = unique_output_path(src)
                    if doc.is_encrypted:
                        doc.authenticate(pw)
                        doc.save(out)
                    else:
                        doc.save(out, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=pw, owner_pw=pw)
                    last_out = out
                elif action == "Split Pages":
                    for idx in range(len(doc)):
                        single = pymupdf.open()
                        single.insert_pdf(doc, from_page=idx, to_page=idx)
                        out = unique_output_path(src.with_name(f"{src.stem} p{idx + 1}.pdf"))
                        single.save(out)
                        single.close()
                        last_out = out
                else:
                    raise ValueError(f"Unknown PDF action: {action}")
        return f"Saved {last_out.name}" if last_out else "PDF job complete"

    def _process_media(self, paths: list[str], action: str, category: str) -> str:
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        if action == "Merge":
            if len(paths) < 2:
                raise ValueError("Select at least 2 files to merge")
            first = Path(paths[0])
            out = unique_output_path(first.with_name(f"{first.stem} merged{first.suffix}"))
            list_file = first.with_name("_ffmpeg_concat.txt")
            list_file.write_text("\n".join(f"file '{Path(p).as_posix()}'" for p in paths), encoding="utf-8")
            try:
                subprocess.run(
                    [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(out)],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            finally:
                list_file.unlink(missing_ok=True)
            return f"Merged into {out.name}"

        ext_map = {
            "MP4": ".mp4", "MOV": ".mov", "MKV": ".mkv", "WebM": ".webm", "AVI": ".avi",
            "GIF": ".gif", "MP3": ".mp3", "M4A": ".m4a", "WAV": ".wav", "FLAC": ".flac",
            "OGG": ".ogg", "Opus": ".opus", "AIFF": ".aiff", "Extract Audio": ".mp3",
        }
        last_out = None
        for raw in paths:
            src = Path(raw)
            if action == "GIF":
                out = unique_output_path(src.with_suffix(".gif"))
                cmd = [
                    ffmpeg, "-y", "-i", str(src),
                    "-vf", "fps=12,scale=480:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
                    str(out),
                ]
            elif action in ext_map:
                out = unique_output_path(src.with_suffix(ext_map[action]))
                cmd = [ffmpeg, "-y", "-i", str(src), str(out)]
            elif action == "Compress MB":
                target_mb = self.params.get("target_mb", 5.0)
                out = unique_output_path(src)
                bitrate_k = max(128, int((target_mb * 8192) / 60))
                cmd = [ffmpeg, "-y", "-i", str(src), "-b:v", f"{bitrate_k}k", "-b:a", "128k", str(out)]
            elif action == "Mute":
                out = unique_output_path(src)
                cmd = [ffmpeg, "-y", "-i", str(src), "-an", "-c:v", "copy", str(out)]
            elif action == "Speed 1.5x":
                out = unique_output_path(src)
                if category == "audio":
                    cmd = [ffmpeg, "-y", "-i", str(src), "-filter:a", "atempo=1.5", str(out)]
                else:
                    cmd = [ffmpeg, "-y", "-i", str(src), "-filter:v", "setpts=0.6667*PTS", "-filter:a", "atempo=1.5", str(out)]
            elif action == "Waveform":
                out = unique_output_path(src.with_suffix(".mp4"))
                cmd = [
                    ffmpeg, "-y", "-i", str(src),
                    "-filter_complex", "[0:a]showwaves=s=1280x720:mode=line:colors=#FF7A00[v]",
                    "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-c:a", "aac", str(out),
                ]
            elif action == "Trim":
                s_pct, e_pct = self.params.get("trim_pct", (0, 100))
                out = unique_output_path(src)
                cmd = [ffmpeg, "-y", "-ss", f"{s_pct}", "-i", str(src), "-t", f"{max(1, e_pct - s_pct)}", "-c", "copy", str(out)]
            else:
                raise ValueError(f"Unknown media action: {action}")

            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            last_out = out
        return f"Saved {last_out.name}" if last_out else "Media job complete"

    def _process_documents(self, paths: list[str]) -> str:
        last_out = None
        for raw in paths:
            src = Path(raw)
            out = unique_output_path(src.with_suffix(".pdf"))
            text = src.read_text(encoding="utf-8", errors="replace")
            story = pymupdf.Story(html=f"<pre style='font-family:sans-serif;white-space:pre-wrap'>{text}</pre>")
            writer = pymupdf.DocumentWriter(str(out))
            mediabox = pymupdf.paper_rect("a4")
            where = mediabox + (36, 36, -36, -36)
            more = True
            while more:
                dev = writer.begin_page(mediabox)
                more, _ = story.place(where)
                story.draw(dev, None)
                writer.end_page()
            writer.close()
            last_out = out
        return f"Saved {last_out.name}" if last_out else "Document converted"

    def _process_subtitles(self, paths: list[str], action: str) -> str:
        ext_map = {"SRT": ".srt", "VTT": ".vtt", "TXT": ".txt"}
        last_out = None
        for raw in paths:
            src = Path(raw)
            content = src.read_text(encoding="utf-8", errors="replace")
            out = unique_output_path(src.with_suffix(ext_map[action]))
            if action == "VTT":
                body = re.sub(r"(\d{2}:\d{2}:\d{2}),(\d{3})", r"\1.\2", content)
                if not body.startswith("WEBVTT"):
                    body = "WEBVTT\n\n" + body
            elif action == "SRT":
                body = re.sub(r"^WEBVTT\s*\n+", "", content)
                body = re.sub(r"(\d{2}:\d{2}:\d{2})\.(\d{3})", r"\1,\2", body)
            else:
                lines = [ln for ln in content.splitlines() if ln.strip() and not ln.strip().isdigit() and "-->" not in ln and ln.strip() != "WEBVTT"]
                body = "\n".join(lines)
            out.write_text(body, encoding="utf-8")
            last_out = out
        return f"Saved {last_out.name}" if last_out else "Subtitle converted"

    def _process_url(self, url: str, action: str) -> str:
        downloads = Path.home() / "Downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        ydl_opts: dict = {"outtmpl": str(downloads / "%(title)s.%(ext)s"), "quiet": True, "no_warnings": True}
        if action in ("MP3", "WAV"):
            ydl_opts["format"] = "bestaudio/best"
            ydl_opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": action.lower()}]
        elif action == "WebM":
            ydl_opts["format"] = "bestvideo[ext=webm]+bestaudio[ext=webm]/best[ext=webm]/best"
        else:
            ydl_opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        return f"Downloaded {action} to Downloads"


class JobRunner(QObject):
    """Dispatches background jobs to QThreadPool and updates ToastHUD."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._hud = ToastHUD()
        self._pool = QThreadPool.globalInstance()

    def run(self, paths: list[str], action: str) -> None:
        params: dict = {}
        if action == "Compress MB":
            val, ok = QInputDialog.getDouble(None, "Compress to Target MB", "Target size (MB):", 2.0, 0.1, 2000.0, 1)
            if not ok:
                return
            params["target_mb"] = val
        elif action == "Password":
            pw, ok = QInputDialog.getText(None, "PDF Password", "Enter password:", QLineEdit.EchoMode.Password)
            if not ok or not pw:
                return
            params["password"] = pw
        elif action == "Organize" and paths:
            dlg = PdfOrganizeDialog(paths[0])
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            params["page_plan"] = dlg.page_plan()
        elif action == "Trim" and paths:
            dlg = TrimDialog(Path(paths[0]).name)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            params["trim_pct"] = dlg.range_percent()

        signals = JobSignals(self)
        signals.started.connect(self._on_started)
        signals.finished.connect(self._on_finished)
        signals.error.connect(self._on_error)

        self._pool.start(ProcessorRunnable(paths, action, signals, params))

    @Slot(str)
    def _on_started(self, msg: str) -> None:
        self._hud.show_message(msg, duration_ms=2500)

    @Slot(str)
    def _on_finished(self, msg: str) -> None:
        if msg.startswith("__COPY_PATH__:"):
            QApplication.clipboard().setText(msg.removeprefix("__COPY_PATH__:"))
            self._hud.show_message("Copied to clipboard", duration_ms=2500)
            return
        self._hud.show_message(msg, duration_ms=3500)

    @Slot(str)
    def _on_error(self, msg: str) -> None:
        self._hud.show_message(msg, duration_ms=4500, is_error=True)
