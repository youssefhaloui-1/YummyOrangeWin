from pathlib import Path

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".avif", ".bmp", ".gif", ".tif", ".tiff", ".heic", ".ico"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".flv", ".wmv"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma", ".opus", ".aiff", ".aif"}
PDF_EXTS = {".pdf"}
DOC_EXTS = {".docx", ".md", ".markdown", ".html", ".htm", ".txt"}
SUB_EXTS = {".srt", ".vtt"}
ARCHIVE_EXTS = {".zip", ".7z", ".rar"}

CONVERT_PETALS: dict[str, list[str]] = {
    "image": ["JPG", "PNG", "WebP", "AVIF", "BMP", "GIF", "PDF", "PPTX"],
    "video": ["MP4", "MOV", "MKV", "WebM", "GIF", "MP3", "M4A", "WAV"],
    "audio": ["MP3", "M4A", "WAV", "FLAC", "OGG", "Opus", "AIFF"],
    "pdf": ["PNG", "JPG", "TXT", "Markdown", "DOCX", "HTML"],
    "document": ["PDF"],
    "subtitle": ["SRT", "VTT", "TXT"],
    "url": ["MP4", "MP3", "WAV", "WebM"],
    "archive": ["ZIP"],
    "mixed": ["ZIP"],
}

TOOLS_PETALS: dict[str, list[str]] = {
    "image": ["Compress", "Resize 50%", "Bg Card", "No EXIF", "Rotate 90°", "OCR Text", "Read QR"],
    "video": ["Compress", "Trim", "Mute", "Get Audio", "Speed 1.5x", "Merge"],
    "audio": ["Compress", "Trim", "Speed 1.5x", "Merge", "Waveform"],
    "pdf": ["Merge", "Split", "Organize", "Compress", "No Meta", "Password"],
    "archive": ["Extract", "ZIP"],
    "mixed": ["ZIP", "Copy Path"],
}

ACTIONS_PETALS: list[str] = ["Copy Path", "Reveal", "Zip", "Move To...", "Float"]


def classify_paths(paths: list[str]) -> str:
    """Classify a list of dragged paths/URLs into a single category."""
    if not paths:
        return "mixed"

    categories: set[str] = set()
    for raw in paths:
        if raw.startswith(("http://", "https://")):
            categories.add("url")
            continue
        p = Path(raw)
        if p.is_dir():
            categories.add("mixed")
            continue
        ext = p.suffix.lower()
        if ext in IMAGE_EXTS:
            categories.add("image")
        elif ext in VIDEO_EXTS:
            categories.add("video")
        elif ext in AUDIO_EXTS:
            categories.add("audio")
        elif ext in PDF_EXTS:
            categories.add("pdf")
        elif ext in DOC_EXTS:
            categories.add("document")
        elif ext in SUB_EXTS:
            categories.add("subtitle")
        elif ext in ARCHIVE_EXTS:
            categories.add("archive")
        else:
            categories.add("mixed")

    if len(categories) == 1:
        return next(iter(categories))
    return "mixed"


def get_petals(wheel_name: str, paths: list[str]) -> list[str]:
    """Return the dynamic petal labels (4-8 short labels) for the given wheel."""
    if wheel_name == "Actions":
        return list(ACTIONS_PETALS)

    category = classify_paths(paths)
    if wheel_name == "Convert":
        return list(CONVERT_PETALS.get(category, CONVERT_PETALS["mixed"]))
    if wheel_name == "Tools":
        return list(TOOLS_PETALS.get(category, TOOLS_PETALS["mixed"]))
    return list(ACTIONS_PETALS)
