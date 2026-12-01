from __future__ import annotations

import base64
import configparser
import csv
import gzip
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET
from xml.dom import minidom

import imageio_ffmpeg
import pefile
import py7zr
from docx import Document
from PIL import Image, ImageDraw, ImageSequence
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle
from striprtf.striprtf import rtf_to_text

# ---------------------------------------------------------------------------
# Format Registry & Categories
# ---------------------------------------------------------------------------

CATEGORIES: dict[str, dict[str, Any]] = {
    "image": {
        "label": "Images & Vectors",
        "formats": ["png", "jpg", "jpeg", "gif", "webp", "svg", "eps", "tiff"],
        "targets": ["png", "jpg", "jpeg", "gif", "webp", "svg", "eps", "tiff", "pdf", "zip"],
    },
    "document": {
        "label": "Documents & Office",
        "formats": ["txt", "docx", "pdf", "rtf", "csv"],
        "targets": ["txt", "docx", "pdf", "rtf", "csv", "json", "xml", "log", "zip"],
    },
    "video": {
        "label": "Video Streams",
        "formats": ["mp4", "mov", "avi", "wmv", "3gp"],
        "targets": ["mp4", "mov", "avi", "wmv", "3gp", "gif", "mp3", "wav", "aac", "flac", "zip"],
    },
    "audio": {
        "label": "Audio Tracks",
        "formats": ["mp3", "wav", "wma", "aac", "flac"],
        "targets": ["mp3", "wav", "wma", "aac", "flac", "zip"],
    },
    "code": {
        "label": "Code & Binaries",
        "formats": ["py", "js", "swift", "bat", "exe", "dll"],
        "targets": ["txt", "json", "xml", "log", "pdf", "docx", "rtf", "zip", "7z"],
    },
    "archive": {
        "label": "Archives",
        "formats": ["zip", "rar", "tar", "gz", "7z"],
        "targets": ["zip", "tar", "gz", "7z"],
    },
    "data": {
        "label": "Config, Data & Logs",
        "formats": ["ini", "xml", "json", "log"],
        "targets": ["json", "xml", "ini", "csv", "txt", "log", "pdf", "docx", "rtf", "zip"],
    },
}

EXTENSION_TO_CATEGORY: dict[str, str] = {}
for _cat, _meta in CATEGORIES.items():
    for _ext in _meta["formats"]:
        EXTENSION_TO_CATEGORY[_ext] = _cat

MIME_TYPES: dict[str, str] = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
    "svg": "image/svg+xml",
    "eps": "application/postscript",
    "tiff": "image/tiff",
    "txt": "text/plain",
    "log": "text/plain",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "rtf": "application/rtf",
    "csv": "text/csv",
    "mp4": "video/mp4",
    "mov": "video/quicktime",
    "avi": "video/x-msvideo",
    "wmv": "video/x-ms-wmv",
    "3gp": "video/3gpp",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "wma": "audio/x-ms-wma",
    "aac": "audio/aac",
    "flac": "audio/flac",
    "zip": "application/zip",
    "rar": "application/vnd.rar",
    "tar": "application/x-tar",
    "gz": "application/gzip",
    "7z": "application/x-7z-compressed",
    "ini": "text/plain",
    "xml": "application/xml",
    "json": "application/json",
    "py": "text/x-python",
    "js": "application/javascript",
    "swift": "text/x-swift",
    "bat": "application/x-bat",
    "exe": "application/vnd.microsoft.portable-executable",
    "dll": "application/x-msdownload",
}


class ConversionError(Exception):
    """Raised when a file conversion fails or is unsupported."""


def normalize_ext(ext: str) -> str:
    ext = ext.lower().strip().lstrip(".")
    if ext == "tif":
        return "tiff"
    return ext


def get_supported_targets(src_ext: str) -> list[str]:
    src = normalize_ext(src_ext)
    cat = EXTENSION_TO_CATEGORY.get(src)
    if not cat:
        return ["txt", "json", "zip", "7z"]
    targets = [t for t in CATEGORIES[cat]["targets"] if t != src]
    # Add archive options if not already present
    for arch in ("zip", "7z"):
        if arch != src and arch not in targets:
            targets.append(arch)
    return targets


def get_ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


def _run_ffmpeg(args: list[str]) -> None:
    exe = get_ffmpeg_exe()
    cmd = [exe, "-y", *args]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        err_tail = (proc.stderr or "").strip()[-600:]
        raise ConversionError(f"FFmpeg transcode failed: {err_tail}")


# ---------------------------------------------------------------------------
# Image & Vector Helpers
# ---------------------------------------------------------------------------

def _svg_to_image(svg_bytes: bytes) -> Image.Image:
    """Lightweight offline SVG rasterizer for standard shapes + embedded images."""
    text = svg_bytes.decode("utf-8", errors="replace")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ConversionError(f"Invalid SVG XML: {exc}") from exc

    def _num(val: str | None, default: float) -> float:
        if not val:
            return default
        m = re.search(r"[-+]?\d*\.?\d+", val)
        return float(m.group()) if m else default

    width = int(max(64, min(4096, _num(root.attrib.get("width"), 512))))
    height = int(max(64, min(4096, _num(root.attrib.get("height"), 512))))
    vb = root.attrib.get("viewBox")
    if vb and ("width" not in root.attrib or "height" not in root.attrib):
        parts = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
        if len(parts) == 4:
            width = int(max(64, min(4096, parts[2])))
            height = int(max(64, min(4096, parts[3])))

    # If the SVG wraps an embedded base64 raster image, decode it directly.
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag == "image":
            href = elem.attrib.get("href") or elem.attrib.get("{http://www.w3.org/1999/xlink}href") or ""
            if href.startswith("data:image/") and ";base64," in href:
                b64_part = href.split(";base64,", 1)[1]
                raw = base64.b64decode(b64_part)
                return Image.open(io.BytesIO(raw)).convert("RGBA")

    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        fill = elem.attrib.get("fill", "#00f0ff")
        if fill.lower() == "none":
            fill = None
        stroke = elem.attrib.get("stroke")
        if stroke and stroke.lower() == "none":
            stroke = None
        sw = int(max(1, _num(elem.attrib.get("stroke-width"), 1)))

        try:
            if tag == "rect":
                x = _num(elem.attrib.get("x"), 0)
                y = _num(elem.attrib.get("y"), 0)
                w = _num(elem.attrib.get("width"), width)
                h = _num(elem.attrib.get("height"), height)
                draw.rectangle([x, y, x + w, y + h], fill=fill, outline=stroke, width=sw)
            elif tag == "circle":
                cx = _num(elem.attrib.get("cx"), width / 2)
                cy = _num(elem.attrib.get("cy"), height / 2)
                r = _num(elem.attrib.get("r"), min(width, height) / 4)
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill, outline=stroke, width=sw)
            elif tag == "ellipse":
                cx = _num(elem.attrib.get("cx"), width / 2)
                cy = _num(elem.attrib.get("cy"), height / 2)
                rx = _num(elem.attrib.get("rx"), width / 4)
                ry = _num(elem.attrib.get("ry"), height / 4)
                draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=fill, outline=stroke, width=sw)
            elif tag == "line":
                x1 = _num(elem.attrib.get("x1"), 0)
                y1 = _num(elem.attrib.get("y1"), 0)
                x2 = _num(elem.attrib.get("x2"), width)
                y2 = _num(elem.attrib.get("y2"), height)
                draw.line([x1, y1, x2, y2], fill=stroke or fill or "#00f0ff", width=sw)
            elif tag in ("polygon", "polyline"):
                pts_raw = re.split(r"[\s,]+", (elem.attrib.get("points") or "").strip())
                nums = [float(p) for p in pts_raw if p]
                pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
                if len(pts) >= 2:
                    if tag == "polygon":
                        draw.polygon(pts, fill=fill, outline=stroke)
                    else:
                        draw.line(pts, fill=stroke or fill or "#00f0ff", width=sw)
            elif tag == "text" and (elem.text or "").strip():
                tx = _num(elem.attrib.get("x"), 16)
                ty = _num(elem.attrib.get("y"), 24)
                draw.text((tx, ty), elem.text.strip(), fill=fill or "#ffffff")
        except Exception:
            continue

    return img


def _image_to_svg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    w, h = img.size
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
        f'  <image width="{w}" height="{h}" href="data:image/png;base64,{b64}"/>\n'
        f'</svg>\n'
    )
    return svg.encode("utf-8")


def _convert_image(src_path: Path, dst_path: Path, src_ext: str, dst_ext: str) -> None:
    if src_ext == "svg":
        img = _svg_to_image(src_path.read_bytes())
    else:
        img = Image.open(src_path)

    if dst_ext == "svg":
        dst_path.write_bytes(_image_to_svg(img.convert("RGBA")))
        return

    pil_formats = {
        "png": "PNG",
        "jpg": "JPEG",
        "jpeg": "JPEG",
        "gif": "GIF",
        "webp": "WEBP",
        "tiff": "TIFF",
        "eps": "EPS",
        "pdf": "PDF",
    }
    fmt = pil_formats[dst_ext]

    # Preserve animation when converting animated GIF <-> WebP
    is_animated = getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1
    if is_animated and dst_ext in ("gif", "webp"):
        frames = [frame.copy().convert("RGBA") for frame in ImageSequence.Iterator(img)]
        duration = img.info.get("duration", 100)
        frames[0].save(
            dst_path,
            format=fmt,
            save_all=True,
            append_images=frames[1:],
            duration=duration,
            loop=img.info.get("loop", 0),
        )
        return

    if dst_ext in ("jpg", "jpeg", "eps", "pdf"):
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[3])
            img = bg
        elif img.mode != "RGB":
            img = img.convert("RGB")
    elif dst_ext == "gif" and img.mode not in ("P", "L", "RGB", "RGBA"):
        img = img.convert("RGBA")

    save_kwargs: dict[str, Any] = {}
    if dst_ext in ("jpg", "jpeg", "webp"):
        save_kwargs["quality"] = 92
    img.save(dst_path, format=fmt, **save_kwargs)


# ---------------------------------------------------------------------------
# Document, Config & Binary Text Extraction / Generation
# ---------------------------------------------------------------------------

def _read_text_from_file(src_path: Path, src_ext: str) -> tuple[str, list[list[str]] | None]:
    """Return (plain_text, optional_table_rows) from any supported document/data/code/binary."""
    if src_ext in ("txt", "log", "py", "js", "swift", "bat", "ini", "xml", "json", "svg"):
        raw = src_path.read_bytes()
        for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
            try:
                return raw.decode(enc), None
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace"), None

    if src_ext == "csv":
        text = src_path.read_text(encoding="utf-8-sig", errors="replace")
        rows = list(csv.reader(io.StringIO(text)))
        return text, rows

    if src_ext == "docx":
        doc = Document(str(src_path))
        lines = [p.text for p in doc.paragraphs]
        rows: list[list[str]] = []
        for tbl in doc.tables:
            for row in tbl.rows:
                row_vals = [cell.text.strip() for cell in row.cells]
                rows.append(row_vals)
                lines.append(" | ".join(row_vals))
        return "\n".join(lines), rows or None

    if src_ext == "pdf":
        reader = PdfReader(str(src_path))
        pages = [(page.extract_text() or "") for page in reader.pages]
        return "\n\n".join(pages).strip(), None

    if src_ext == "rtf":
        raw = src_path.read_text(encoding="utf-8", errors="replace")
        return rtf_to_text(raw), None

    if src_ext in ("exe", "dll"):
        report = _inspect_pe_binary(src_path)
        return json.dumps(report, indent=2), None

    raise ConversionError(f"Cannot extract text from .{src_ext}")


def _inspect_pe_binary(src_path: Path) -> dict[str, Any]:
    raw = src_path.read_bytes()
    sha256 = hashlib.sha256(raw).hexdigest()
    info: dict[str, Any] = {
        "filename": src_path.name,
        "size_bytes": len(raw),
        "sha256": sha256,
    }
    try:
        pe = pefile.PE(data=raw)
        info["machine"] = hex(pe.FILE_HEADER.Machine)
        info["timestamp"] = pe.FILE_HEADER.TimeDateStamp
        info["entry_point"] = hex(pe.OPTIONAL_HEADER.AddressOfEntryPoint)
        info["image_base"] = hex(pe.OPTIONAL_HEADER.ImageBase)
        info["sections"] = [
            {
                "name": s.Name.decode("utf-8", errors="replace").rstrip("\x00"),
                "virtual_address": hex(s.VirtualAddress),
                "virtual_size": s.Misc_VirtualSize,
                "raw_size": s.SizeOfRawData,
            }
            for s in pe.sections
        ]
        imports: list[dict[str, Any]] = []
        if hasattr(pe, "DIRECTORY_ENTRY_IMPORT"):
            for entry in pe.DIRECTORY_ENTRY_IMPORT[:30]:
                dll_name = entry.dll.decode("utf-8", errors="replace")
                funcs = [
                    (imp.name.decode("utf-8", errors="replace") if imp.name else f"ord_{imp.ordinal}")
                    for imp in entry.imports[:25]
                ]
                imports.append({"dll": dll_name, "functions": funcs})
        info["imports"] = imports
    except Exception as exc:
        info["pe_parse_note"] = f"Non-standard or packed PE: {exc}"

    ascii_strings = re.findall(rb"[\x20-\x7e]{6,}", raw)[:60]
    info["sample_strings"] = [s.decode("ascii", errors="ignore") for s in ascii_strings]
    return info


def _parse_structured_data(src_path: Path, src_ext: str) -> Any:
    text, rows = _read_text_from_file(src_path, src_ext)
    if src_ext == "json":
        return json.loads(text)
    if src_ext == "ini":
        cp = configparser.ConfigParser()
        cp.read_string(text)
        data: dict[str, Any] = {}
        if cp.defaults():
            data["DEFAULT"] = dict(cp.defaults())
        for sec in cp.sections():
            data[sec] = dict(cp.items(sec))
        return data
    if src_ext == "xml":
        root = ET.fromstring(text)
        return _xml_elem_to_dict(root)
    if src_ext == "csv" and rows:
        if len(rows) > 1:
            headers = rows[0]
            return [
                {headers[i] if i < len(headers) else f"col_{i}": val for i, val in enumerate(r)}
                for r in rows[1:]
            ]
        return rows
    if src_ext in ("exe", "dll"):
        return _inspect_pe_binary(src_path)
    return {
        "filename": src_path.name,
        "format": src_ext,
        "line_count": len(text.splitlines()),
        "lines": text.splitlines(),
    }


def _xml_elem_to_dict(elem: ET.Element) -> Any:
    children = list(elem)
    if not children:
        val = (elem.text or "").strip()
        if elem.attrib:
            return {"@attributes": elem.attrib, "#text": val}
        return val
    result: dict[str, Any] = {}
    if elem.attrib:
        result["@attributes"] = elem.attrib
    for child in children:
        tag = child.tag.split("}")[-1]
        cval = _xml_elem_to_dict(child)
        if tag in result:
            if not isinstance(result[tag], list):
                result[tag] = [result[tag]]
            result[tag].append(cval)
        else:
            result[tag] = cval
    return {elem.tag.split("}")[-1]: result} if elem.tag else result


def _dict_to_xml_element(tag: str, data: Any) -> ET.Element:
    safe_tag = re.sub(r"[^a-zA-Z0-9_-]", "_", tag) or "item"
    if safe_tag[0].isdigit():
        safe_tag = f"n_{safe_tag}"
    elem = ET.Element(safe_tag)
    if isinstance(data, dict):
        for k, v in data.items():
            if k == "@attributes" and isinstance(v, dict):
                for ak, av in v.items():
                    elem.set(str(ak), str(av))
            elif isinstance(v, list):
                for item in v:
                    elem.append(_dict_to_xml_element(str(k), item))
            else:
                elem.append(_dict_to_xml_element(str(k), v))
    elif isinstance(data, list):
        for item in data:
            elem.append(_dict_to_xml_element("item", item))
    else:
        elem.text = "" if data is None else str(data)
    return elem


def _write_pdf(dst_path: Path, text: str, rows: list[list[str]] | None = None, is_code: bool = False) -> None:
    doc = SimpleDocTemplate(str(dst_path), pagesize=letter, leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    story: list[Any] = []

    if rows and len(rows) > 0:
        # Cap columns/rows to keep ReportLab layout clean
        trimmed = [r[:12] for r in rows[:500]]
        tbl = Table(trimmed, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#00f0ff")),
                    ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#94a3b8")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(tbl)
    elif is_code:
        code_style = ParagraphStyle("Code", parent=styles["Code"], fontName="Courier", fontSize=8, leading=10)
        for chunk in text.splitlines():
            story.append(Preformatted(chunk or " ", code_style))
    else:
        body_style = styles["Normal"]
        for para in text.splitlines():
            safe = html.escape(para) if para.strip() else "&nbsp;"
            story.append(Paragraph(safe, body_style))
            story.append(Spacer(1, 4))

    if not story:
        story.append(Paragraph("(Empty document)", styles["Normal"]))
    doc.build(story)


def _write_docx(dst_path: Path, text: str, rows: list[list[str]] | None = None) -> None:
    doc = Document()
    if rows and len(rows) > 0:
        cols = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=cols)
        table.style = "Table Grid"
        for r_idx, row in enumerate(rows):
            for c_idx, val in enumerate(row):
                table.cell(r_idx, c_idx).text = val
    else:
        for line in text.splitlines():
            doc.add_paragraph(line)
    doc.save(str(dst_path))


def _write_rtf(dst_path: Path, text: str) -> None:
    escaped = (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("\r\n", "\n")
        .replace("\n", "\\par\n")
    )
    rtf = "{\\rtf1\\ansi\\deff0{\\fonttbl{\\f0 Consolas;}}\\f0\\fs20 " + escaped + "}"
    dst_path.write_text(rtf, encoding="utf-8")


def _write_csv(dst_path: Path, text: str, structured: Any = None, rows: list[list[str]] | None = None) -> None:
    buf = io.StringIO()
    writer = csv.writer(buf)
    if rows:
        writer.writerows(rows)
    elif isinstance(structured, list) and structured and isinstance(structured[0], dict):
        headers = list(structured[0].keys())
        writer.writerow(headers)
        for item in structured:
            writer.writerow([item.get(h, "") for h in headers])
    elif isinstance(structured, dict):
        writer.writerow(["key", "value"])
        for k, v in structured.items():
            writer.writerow([k, json.dumps(v) if isinstance(v, (dict, list)) else v])
    else:
        writer.writerow(["line", "content"])
        for idx, line in enumerate(text.splitlines(), start=1):
            writer.writerow([idx, line])
    dst_path.write_text(buf.getvalue(), encoding="utf-8", newline="")


def _write_ini(dst_path: Path, structured: Any) -> None:
    cp = configparser.ConfigParser()
    if isinstance(structured, dict):
        for sec, val in structured.items():
            if isinstance(val, dict):
                cp[str(sec)] = {str(k): str(v) for k, v in val.items()}
            else:
                if "DEFAULT" not in cp:
                    cp["DEFAULT"] = {}
                cp["DEFAULT"][str(sec)] = str(val)
    else:
        cp["data"] = {"value": json.dumps(structured)}
    with open(dst_path, "w", encoding="utf-8") as fh:
        cp.write(fh)


def _convert_text_or_data(src_path: Path, dst_path: Path, src_ext: str, dst_ext: str) -> None:
    text, rows = _read_text_from_file(src_path, src_ext)
    is_code = src_ext in ("py", "js", "swift", "bat", "json", "xml", "ini", "log")

    if dst_ext in ("txt", "log"):
        dst_path.write_text(text, encoding="utf-8")
    elif dst_ext == "pdf":
        _write_pdf(dst_path, text, rows=rows, is_code=is_code)
    elif dst_ext == "docx":
        _write_docx(dst_path, text, rows=rows)
    elif dst_ext == "rtf":
        _write_rtf(dst_path, text)
    elif dst_ext == "json":
        structured = _parse_structured_data(src_path, src_ext)
        dst_path.write_text(json.dumps(structured, indent=2, ensure_ascii=False), encoding="utf-8")
    elif dst_ext == "xml":
        structured = _parse_structured_data(src_path, src_ext)
        root_elem = _dict_to_xml_element("document", structured)
        raw_xml = ET.tostring(root_elem, encoding="utf-8")
        pretty = minidom.parseString(raw_xml).toprettyxml(indent="  ")
        dst_path.write_text(pretty, encoding="utf-8")
    elif dst_ext == "csv":
        structured = _parse_structured_data(src_path, src_ext) if src_ext in ("json", "ini", "xml") else None
        _write_csv(dst_path, text, structured=structured, rows=rows)
    elif dst_ext == "ini":
        structured = _parse_structured_data(src_path, src_ext)
        _write_ini(dst_path, structured)
    else:
        raise ConversionError(f"Unsupported target format .{dst_ext} for .{src_ext}")


# ---------------------------------------------------------------------------
# Audio & Video (FFmpeg)
# ---------------------------------------------------------------------------

def _convert_media(src_path: Path, dst_path: Path, src_ext: str, dst_ext: str) -> None:
    if dst_ext == "gif":
        _run_ffmpeg([
            "-i", str(src_path),
            "-vf", "fps=12,scale=480:-1:flags=lanczos",
            "-loop", "0",
            str(dst_path),
        ])
        return

    audio_args: dict[str, list[str]] = {
        "mp3": ["-vn", "-c:a", "libmp3lame", "-b:a", "192k"],
        "wav": ["-vn", "-c:a", "pcm_s16le"],
        "wma": ["-vn", "-c:a", "wmav2", "-b:a", "192k"],
        "aac": ["-vn", "-c:a", "aac", "-b:a", "192k"],
        "flac": ["-vn", "-c:a", "flac"],
    }
    if dst_ext in audio_args:
        _run_ffmpeg(["-i", str(src_path), *audio_args[dst_ext], str(dst_path)])
        return

    video_args: dict[str, list[str]] = {
        "mp4": ["-c:v", "libx264", "-preset", "fast", "-c:a", "aac", "-movflags", "+faststart"],
        "mov": ["-c:v", "libx264", "-preset", "fast", "-c:a", "aac"],
        "avi": ["-c:v", "mpeg4", "-q:v", "5", "-c:a", "libmp3lame"],
        "wmv": ["-c:v", "wmv2", "-b:v", "1500k", "-c:a", "wmav2"],
        "3gp": ["-vf", "scale=352:288", "-c:v", "h263", "-c:a", "aac", "-ar", "8000", "-ac", "1"],
    }
    if dst_ext in video_args:
        _run_ffmpeg(["-i", str(src_path), *video_args[dst_ext], str(dst_path)])
        return

    raise ConversionError(f"Unsupported media target .{dst_ext}")


# ---------------------------------------------------------------------------
# Archives (.zip, .rar, .tar, .gz, .7z)
# ---------------------------------------------------------------------------

def _extract_archive(src_path: Path, src_ext: str, extract_dir: Path) -> None:
    if src_ext == "zip":
        with zipfile.ZipFile(src_path, "r") as zf:
            zf.extractall(extract_dir)
    elif src_ext == "tar":
        with tarfile.open(src_path, "r:*") as tf:
            tf.extractall(extract_dir, filter="data")
    elif src_ext == "gz":
        if src_path.name.lower().endswith(".tar.gz") or tarfile.is_tarfile(src_path):
            with tarfile.open(src_path, "r:gz") as tf:
                tf.extractall(extract_dir, filter="data")
        else:
            inner_name = src_path.stem or "extracted_file"
            with gzip.open(src_path, "rb") as gz_in, open(extract_dir / inner_name, "wb") as out:
                shutil.copyfileobj(gz_in, out)
    elif src_ext == "7z":
        with py7zr.SevenZipFile(src_path, mode="r") as sz:
            sz.extractall(path=extract_dir)
    elif src_ext == "rar":
        seven_zip = shutil.which("7z") or shutil.which("unrar")
        if not seven_zip:
            raise ConversionError(
                "Extracting .rar requires 7z or unrar installed on the host system."
            )
        cmd = [seven_zip, "x", "-y", f"-o{extract_dir}", str(src_path)] if "7z" in seven_zip.lower() else [seven_zip, "x", "-y", str(src_path), str(extract_dir)]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if proc.returncode != 0:
            raise ConversionError(f"RAR extraction failed: {proc.stderr[-300:]}")
    else:
        raise ConversionError(f"Unsupported archive source .{src_ext}")


def _pack_directory(src_dir: Path, dst_path: Path, dst_ext: str) -> None:
    files = [p for p in src_dir.rglob("*") if p.is_file()]
    if dst_ext == "zip":
        with zipfile.ZipFile(dst_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in files:
                zf.write(f, arcname=f.relative_to(src_dir))
    elif dst_ext == "tar":
        with tarfile.open(dst_path, "w") as tf:
            for f in files:
                tf.add(f, arcname=f.relative_to(src_dir))
    elif dst_ext == "gz":
        if len(files) == 1:
            with open(files[0], "rb") as fin, gzip.open(dst_path, "wb") as gz_out:
                shutil.copyfileobj(fin, gz_out)
        else:
            with tarfile.open(dst_path, "w:gz") as tf:
                for f in files:
                    tf.add(f, arcname=f.relative_to(src_dir))
    elif dst_ext == "7z":
        with py7zr.SevenZipFile(dst_path, mode="w") as sz:
            for f in files:
                sz.write(f, arcname=str(f.relative_to(src_dir)))
    else:
        raise ConversionError(f"Unsupported archive target .{dst_ext}")


def _convert_archive(src_path: Path, dst_path: Path, src_ext: str, dst_ext: str) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        extract_dir = Path(tmpdir) / "extracted"
        extract_dir.mkdir(parents=True, exist_ok=True)
        if src_ext in ("zip", "rar", "tar", "gz", "7z"):
            _extract_archive(src_path, src_ext, extract_dir)
        else:
            shutil.copy2(src_path, extract_dir / src_path.name)
        _pack_directory(extract_dir, dst_path, dst_ext)


# ---------------------------------------------------------------------------
# Main Public Entry Point
# ---------------------------------------------------------------------------

def convert_file(src_path: Path, dst_path: Path, target_ext: str) -> Path:
    src_ext = normalize_ext(src_path.suffix)
    dst_ext = normalize_ext(target_ext)

    if not src_path.exists():
        raise ConversionError("Source file not found.")

    if src_ext == dst_ext:
        shutil.copy2(src_path, dst_path)
        return dst_path

    # Any file -> Archive (.zip, .tar, .gz, .7z)
    if dst_ext in ("zip", "tar", "gz", "7z"):
        _convert_archive(src_path, dst_path, src_ext, dst_ext)
        return dst_path

    # Image / Vector -> Image / Vector / PDF
    if src_ext in CATEGORIES["image"]["formats"] and (
        dst_ext in CATEGORIES["image"]["formats"] or dst_ext == "pdf"
    ):
        _convert_image(src_path, dst_path, src_ext, dst_ext)
        return dst_path

    # Video / Audio -> Video / Audio / GIF
    if src_ext in (*CATEGORIES["video"]["formats"], *CATEGORIES["audio"]["formats"]):
        _convert_media(src_path, dst_path, src_ext, dst_ext)
        return dst_path

    # Documents, Config, Data, Code, Binaries -> Text/Doc/Structured formats
    _convert_text_or_data(src_path, dst_path, src_ext, dst_ext)
    return dst_path
