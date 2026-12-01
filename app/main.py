from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from app.converter import (
    CATEGORIES,
    EXTENSION_TO_CATEGORY,
    MIME_TYPES,
    ConversionError,
    convert_file,
    get_ffmpeg_exe,
    get_supported_targets,
    normalize_ext,
)

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = Path(sys._MEIPASS) / "app"
else:
    BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="CYBERCONVERT // Universal File Transmuter", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    index_path = STATIC_DIR / "index.html"
    return HTMLResponse(index_path.read_text(encoding="utf-8"))


@app.get("/api/health")
async def health() -> dict[str, object]:
    ffmpeg_ok = False
    try:
        ffmpeg_ok = Path(get_ffmpeg_exe()).exists()
    except Exception:
        ffmpeg_ok = False
    return {"status": "ONLINE", "ffmpeg": ffmpeg_ok}


@app.get("/api/formats")
async def list_formats() -> dict[str, object]:
    return {
        "categories": CATEGORIES,
        "extension_to_category": EXTENSION_TO_CATEGORY,
    }


@app.get("/api/targets")
async def list_targets(ext: str = Query(..., min_length=1)) -> dict[str, object]:
    norm = normalize_ext(ext)
    return {
        "source": norm,
        "category": EXTENSION_TO_CATEGORY.get(norm, "other"),
        "targets": get_supported_targets(norm),
    }


@app.post("/api/convert-local")
async def convert_local_endpoint(
    file_path: str = Form(...),
    target_format: str = Form(...),
) -> FileResponse:
    src_path = Path(file_path)
    if not src_path.is_file():
        raise HTTPException(status_code=404, detail="Local source file not found.")

    dst_ext = normalize_ext(target_format)
    if not dst_ext or not dst_ext.isalnum():
        raise HTTPException(status_code=400, detail="Invalid target format.")

    stem = src_path.stem or "converted"
    tmpdir = Path(tempfile.mkdtemp(prefix="cyberconvert_"))
    out_filename = f"{stem}.{dst_ext}"
    dst_path = tmpdir / out_filename

    start = time.perf_counter()
    try:
        convert_file(src_path, dst_path, dst_ext)
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        out_size = dst_path.stat().st_size
        media_type = MIME_TYPES.get(dst_ext, "application/octet-stream")

        return FileResponse(
            path=str(dst_path),
            filename=out_filename,
            media_type=media_type,
            headers={
                "X-Conversion-Time-Ms": str(elapsed_ms),
                "X-Output-Size": str(out_size),
                "Access-Control-Expose-Headers": "X-Conversion-Time-Ms, X-Output-Size, Content-Disposition",
            },
            background=BackgroundTask(shutil.rmtree, tmpdir, True),
        )
    except ConversionError as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Conversion error: {exc}") from exc


@app.post("/api/convert")
async def convert_endpoint(
    file: UploadFile = File(...),
    target_format: str = Form(...),
) -> FileResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing uploaded filename.")

    dst_ext = normalize_ext(target_format)
    if not dst_ext or not dst_ext.isalnum():
        raise HTTPException(status_code=400, detail="Invalid target format.")

    orig_name = Path(file.filename).name
    stem = Path(orig_name).stem or "converted"
    src_ext = normalize_ext(Path(orig_name).suffix)

    tmpdir = Path(tempfile.mkdtemp(prefix="cyberconvert_"))
    src_path = tmpdir / f"input.{src_ext or 'bin'}"
    out_filename = f"{stem}.{dst_ext}"
    dst_path = tmpdir / out_filename

    start = time.perf_counter()
    try:
        with open(src_path, "wb") as buf:
            shutil.copyfileobj(file.file, buf)

        convert_file(src_path, dst_path, dst_ext)
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        out_size = dst_path.stat().st_size
        media_type = MIME_TYPES.get(dst_ext, "application/octet-stream")

        return FileResponse(
            path=str(dst_path),
            filename=out_filename,
            media_type=media_type,
            headers={
                "X-Conversion-Time-Ms": str(elapsed_ms),
                "X-Output-Size": str(out_size),
                "Access-Control-Expose-Headers": "X-Conversion-Time-Ms, X-Output-Size, Content-Disposition",
            },
            background=BackgroundTask(shutil.rmtree, tmpdir, True),
        )
    except ConversionError as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Conversion error: {exc}") from exc
