# Cyberconvert By Love Boi

A compact, native Windows **Cyberpunk Radial Dial** universal file converter powered by Python, FastAPI, Pillow, FFmpeg, and PyWebView.

- **GitHub**: https://github.com/MRMARVELLOVEBOI
- **Web Page**: https://iyppan.github.io/IYAPPAN/

## Features
- **Compact Cyberpunk Popup App**: Circular center drop/upload core with a rotating radial format dial and smooth format slider.
- **Images & Vectors**: `.png`, `.jpg`/`.jpeg`, `.gif`, `.webp`, `.svg`, `.eps`, `.tiff` → raster, `.svg`, `.pdf`, `.zip`.
- **Documents & Office**: `.txt`, `.docx`, `.pdf`, `.rtf`, `.csv` → `.txt`, `.docx`, `.pdf`, `.rtf`, `.csv`, `.json`, `.xml`, `.log`.
- **Video & Audio**: `.mp4`, `.mov`, `.avi`, `.wmv`, `.3gp`, `.mp3`, `.wav`, `.wma`, `.aac`, `.flac` (plus video → `.gif` and audio extraction).
- **Archives**: `.zip`, `.rar` (with `7z`/`unrar`), `.tar`, `.gz`, `.7z`.
- **Code, Config, Data & Binaries**: `.py`, `.js`, `.swift`, `.bat`, `.ini`, `.xml`, `.json`, `.log`, plus PE inspection for `.exe` and `.dll`.

## Download & Install (Windows)
1. Download **`CyberConvert_Setup.exe`** from the [Releases](../../releases) page.
2. Run `CyberConvert_Setup.exe` and click **INSTALL CYBERCONVERT**.
3. Launch **CyberConvert** from your **Desktop** or **Windows Start Menu**.


### ⚠️ Windows SmartScreen Notice

Because **CyberConvert** is a free, open-source tool distributed without a paid commercial code-signing certificate, Windows Defender SmartScreen may display an **"Unknown Publisher"** or **"Windows protected your PC"** warning when you first run the installer.

To install safely:
1. Click **More info** on the SmartScreen popup.
2. Click **Run anyway** at the bottom to launch the setup.

*(Optional)* You can also right-click the downloaded `.exe` file, open **Properties**, check **Unblock** at the bottom of the General tab, and click **Apply** before running it.


## Run from Source
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\pythonw.exe desktop_app.py
```

## Run Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
