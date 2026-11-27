"""Document text extraction: embedded PDF text first, Tesseract OCR for scans and images, plain text for e-mails.

External tools (pdftoppm, tesseract) run as subprocesses with timeouts and a page cap. Documents are untrusted
data: nothing in them is executed or interpreted as an instruction.
"""
from __future__ import annotations

import io
import logging
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..config import Settings

log = logging.getLogger("finance.ocr")


class OcrError(RuntimeError):
    pass


@dataclass
class ExtractedText:
    text: str
    method: str  # pdf_text | pdf_ocr | image_ocr | plain_text | failed
    confidence: float | None  # mean word confidence 0-100 for OCR; None for embedded text
    pages: int
    error: str | None = None


def sniff(data: bytes, filename: str) -> str:
    """Return a content type from magic bytes (the client-supplied type is not trusted)."""
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    try:
        txt = data.decode("utf-8")
    except UnicodeDecodeError:
        return "application/octet-stream"
    printable = sum(ch.isprintable() or ch in "\r\n\t" for ch in txt)
    return "text/plain" if txt and printable / len(txt) > 0.97 else "application/octet-stream"


def alnum_count(text: str) -> int:
    return sum(ch.isalnum() for ch in text)


def _tesseract_tsv(image: Path, s: Settings) -> tuple[str, float | None]:
    try:
        proc = subprocess.run([s.tesseract_cmd, str(image), "stdout", "--psm", "6", "tsv"], capture_output=True,
                              timeout=s.ocr_timeout_seconds, check=False)
    except FileNotFoundError as exc:
        raise OcrError("tesseract is not installed") from exc
    except subprocess.TimeoutExpired as exc:
        raise OcrError(f"OCR timed out after {s.ocr_timeout_seconds:.0f}s") from exc
    if proc.returncode != 0:
        raise OcrError(f"tesseract failed: {proc.stderr.decode(errors='replace')[:200]}")
    lines: dict[tuple, list[str]] = {}
    confs: list[float] = []
    for row in proc.stdout.decode("utf-8", errors="replace").splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5":
            continue
        word = cols[11].strip()
        if not word:
            continue
        try:
            conf = float(cols[10])
        except ValueError:
            conf = -1
        if conf >= 0:
            confs.append(conf)
        lines.setdefault((int(cols[1]), int(cols[2]), int(cols[3]), int(cols[4])), []).append(word)
    text = "\n".join(" ".join(ws) for _, ws in sorted(lines.items()))
    return text, (sum(confs) / len(confs) if confs else None)


def extract_text(data: bytes, content_type: str, s: Settings) -> ExtractedText:
    if content_type == "text/plain":
        return ExtractedText(data.decode("utf-8"), "plain_text", None, 1)
    if content_type == "application/pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            pages = len(reader.pages)
            text = "\n".join((p.extract_text(extraction_mode="layout") or "") for p in reader.pages[: s.ocr_max_pages])
        except Exception as exc:  # malformed PDF: treat as unreadable, never crash the request
            return ExtractedText("", "failed", None, 0, f"PDF could not be parsed: {type(exc).__name__}")
        if alnum_count(text) >= s.min_text_chars:
            return ExtractedText(_clean(text), "pdf_text", None, pages)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.pdf"
            src.write_bytes(data)
            try:
                subprocess.run([s.pdftoppm_cmd, "-r", str(s.ocr_dpi), "-l", str(s.ocr_max_pages), "-png", str(src), str(Path(tmp) / "p")],
                               capture_output=True, timeout=s.ocr_timeout_seconds, check=True)
            except FileNotFoundError:
                return ExtractedText("", "failed", None, pages, "pdftoppm (poppler-utils) is not installed")
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as exc:
                return ExtractedText("", "failed", None, pages, f"PDF rasterisation failed: {type(exc).__name__}")
            texts, confs = [], []
            try:
                for img in sorted(Path(tmp).glob("p*.png")):
                    t, c = _tesseract_tsv(img, s)
                    texts.append(t)
                    if c is not None:
                        confs.append(c)
            except OcrError as exc:
                return ExtractedText("", "failed", None, pages, str(exc))
        return ExtractedText("\n".join(texts), "pdf_ocr", (sum(confs) / len(confs) if confs else None), pages)
    if content_type.startswith("image/"):
        with tempfile.TemporaryDirectory() as tmp:
            ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/tiff": ".tif"}[content_type]
            src = Path(tmp) / f"in{ext}"
            src.write_bytes(data)
            try:
                t, c = _tesseract_tsv(src, s)
            except OcrError as exc:
                return ExtractedText("", "failed", None, 1, str(exc))
        return ExtractedText(t, "image_ocr", c, 1)
    return ExtractedText("", "failed", None, 0, f"unsupported content type {content_type}")


def _clean(text: str) -> str:
    return "\n".join(re.sub(r"[ \t]+$", "", ln) for ln in text.splitlines())
