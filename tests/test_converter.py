from __future__ import annotations

import json
import struct
import tempfile
import wave
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.converter import convert_file, get_ffmpeg_exe
from app.main import app


def _make_sample_png(path: Path) -> None:
    img = Image.new("RGBA", (64, 64), (0, 240, 255, 255))
    img.save(path, format="PNG")


def _make_sample_wav(path: Path) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"".join(struct.pack("<h", 0) for _ in range(8000)))


def test_image_and_vector_conversions() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        png = d / "sample.png"
        _make_sample_png(png)

        for ext in ("jpg", "gif", "webp", "tiff", "eps", "svg", "pdf"):
            out = d / f"out.{ext}"
            convert_file(png, out, ext)
            assert out.exists() and out.stat().st_size > 0, f"Failed PNG -> {ext}"

        # SVG -> PNG roundtrip
        svg_in = d / "out.svg"
        png_back = d / "back.png"
        convert_file(svg_in, png_back, "png")
        assert png_back.exists() and png_back.stat().st_size > 0


def test_document_and_data_conversions() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        txt = d / "notes.txt"
        txt.write_text("Cyberpunk 2077\nLine two", encoding="utf-8")

        for ext in ("docx", "pdf", "rtf", "json", "xml", "csv", "log"):
            out = d / f"notes.{ext}"
            convert_file(txt, out, ext)
            assert out.exists() and out.stat().st_size > 0, f"Failed TXT -> {ext}"

        # DOCX -> PDF, PDF -> TXT, INI <-> JSON <-> XML
        docx_file = d / "notes.docx"
        pdf_from_docx = d / "from_docx.pdf"
        convert_file(docx_file, pdf_from_docx, "pdf")
        assert pdf_from_docx.exists() and pdf_from_docx.stat().st_size > 0

        txt_from_pdf = d / "from_pdf.txt"
        convert_file(pdf_from_docx, txt_from_pdf, "txt")
        assert "Cyberpunk" in txt_from_pdf.read_text(encoding="utf-8")

        ini = d / "cfg.ini"
        ini.write_text("[core]\nmode = neon\nport = 8000\n", encoding="utf-8")
        j = d / "cfg.json"
        convert_file(ini, j, "json")
        parsed = json.loads(j.read_text(encoding="utf-8"))
        assert parsed["core"]["mode"] == "neon"

        x = d / "cfg.xml"
        convert_file(j, x, "xml")
        assert "<mode>neon</mode>" in x.read_text(encoding="utf-8")


def test_archive_conversions() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        src = d / "hello.txt"
        src.write_text("archive payload", encoding="utf-8")

        z = d / "pack.zip"
        convert_file(src, z, "zip")
        assert z.exists()

        sz = d / "pack.7z"
        convert_file(z, sz, "7z")
        assert sz.exists() and sz.stat().st_size > 0

        tar = d / "pack.tar"
        convert_file(sz, tar, "tar")
        assert tar.exists() and tar.stat().st_size > 0

        gz = d / "pack.gz"
        convert_file(tar, gz, "gz")
        assert gz.exists() and gz.stat().st_size > 0


def test_audio_and_video_conversions() -> None:
    assert Path(get_ffmpeg_exe()).exists()
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        wav = d / "tone.wav"
        _make_sample_wav(wav)

        for ext in ("mp3", "aac", "flac"):
            out = d / f"tone.{ext}"
            convert_file(wav, out, ext)
            assert out.exists() and out.stat().st_size > 0, f"Failed WAV -> {ext}"


def test_code_and_binary_inspection() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        py_file = d / "script.py"
        py_file.write_text("print('wake up samurai')\n", encoding="utf-8")
        pdf_out = d / "script.pdf"
        convert_file(py_file, pdf_out, "pdf")
        assert pdf_out.exists() and pdf_out.stat().st_size > 0


def test_api_endpoints() -> None:
    client = TestClient(app)
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ONLINE"

    fmt_res = client.get("/api/formats")
    assert fmt_res.status_code == 200
    assert "image" in fmt_res.json()["categories"]

    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "test.png"
        _make_sample_png(png)
        with open(png, "rb") as fh:
            conv_res = client.post(
                "/api/convert",
                files={"file": ("test.png", fh, "image/png")},
                data={"target_format": "webp"},
            )
        assert conv_res.status_code == 200
        assert len(conv_res.content) > 0
