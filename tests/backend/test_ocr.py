"""Text extraction paths with the real tools (pypdf, pdftoppm, tesseract) on the synthetic corpus."""
import shutil
from pathlib import Path

import pytest

from app.config import get_settings
from app.services.ocr import extract_text, sniff

INV = Path(__file__).resolve().parents[2] / "sample-data" / "invoices"
needs_ocr = pytest.mark.skipif(not (shutil.which("tesseract") and shutil.which("pdftoppm")), reason="tesseract/poppler not installed")


def _run(name):
    data = (INV / name).read_bytes()
    return extract_text(data, sniff(data, name), get_settings())


def test_sniff_uses_magic_bytes_not_extension():
    assert sniff(b"%PDF-1.4 ...", "x.png") == "application/pdf"
    assert sniff(b"\x89PNG\r\n\x1a\nxxxx", "x.pdf") == "image/png"
    assert sniff(b"\xff\xd8\xffxx", "") == "image/jpeg"
    assert sniff("Invoice No: 1\nTotal: 2.00".encode(), "x.exe") == "text/plain"
    assert sniff(b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff", "x.txt") == "application/octet-stream"


def test_text_pdf_uses_embedded_text():
    r = _run("INV001-qos-clean.pdf")
    assert r.method == "pdf_text" and r.confidence is None and "Invoice No: QOS-20260100" in r.text


@needs_ocr
def test_scanned_png_goes_through_tesseract():
    r = _run("INV028-kfc-clean.png")
    assert r.method == "image_ocr" and r.confidence and r.confidence > 60
    assert "KFC-20260127" in r.text


@needs_ocr
def test_image_only_pdf_is_rasterised_then_ocrd():
    r = _run("INV009-tws-clean.pdf")
    assert r.method == "pdf_ocr" and r.confidence is not None and "TWS" in r.text


@needs_ocr
def test_unreadable_scan_yields_little_text():
    r = _run("INV047-qos-unreadable.png")
    assert sum(c.isalnum() for c in r.text) < 40


def test_corrupt_pdf_is_reported_not_raised():
    r = extract_text(b"%PDF-1.7\n garbage", "application/pdf", get_settings())
    assert r.method in ("failed", "pdf_ocr") and r.text.strip() == ""


def test_missing_tesseract_binary_is_a_clean_failure(monkeypatch):
    s = get_settings().model_copy(update={"tesseract_cmd": "/nonexistent/tesseract"})
    data = (INV / "INV028-kfc-clean.png").read_bytes()
    r = extract_text(data, "image/png", s)
    assert r.method == "failed" and "not installed" in r.error
