# YummyOrange for Windows

A lightweight Windows system-tray utility inspired by [furqan4545/yummyorange](https://github.com/furqan4545/yummyorange). Drag any file(s) or folder(s) and tap a modifier key mid-drag to open a sleek radial wheel right under your cursor.

## Setup

```powershell
py -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

The app runs silently in the Windows System Tray (orange circle icon) with **Show Shelf** and **Quit** options.

## How to Use

1. **Start dragging** one or more files, folders, or URLs.
2. **Tap a modifier key** mid-drag to open a radial wheel at the cursor:
   - **Shift → Convert**: Format conversions tailored to the dragged file type (e.g., `JPG`, `PNG`, `WebP`, `PDF`, `PPTX` for images; `MP4`, `MOV`, `GIF`, `MP3` for video; `ZIP` for folders/archives).
   - **Ctrl → Tools**: Quick utilities such as `Compress`, `Resize 50%`, `Bg Card`, `No EXIF`, `Rotate 90°`, `OCR Text`, `Read QR`, PDF `Merge` / `Split` / `Organize` / `Password`, and media `Trim` / `Mute` / `Speed 1.5x` / `Waveform`.
   - **Alt → Actions**: `Copy Path`, `Reveal` in Explorer, `Zip`, `Move To...` Desktop, or `Float` on Shelf.
3. **Release** over a petal to run the action in the background (outputs are saved next to the original file as `name.ext` or `name 2.ext`). Release in the center deadzone, outside the wheel, or press **Esc** to cancel.

## Floating Shelf

Choose **Float** from the **Alt (Actions)** wheel—or click **Show Shelf** in the system tray menu—to open an always-on-top mini shelf holding your file cards so you can drag them into any app or browser later.
