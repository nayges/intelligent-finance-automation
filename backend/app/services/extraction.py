"""Rule-based structured extraction from invoice text (no LLM, deterministic).

Handles the label variants seen in the synthetic corpus (English and German/English labels, ISO, long-form and
dotted dates, US and EU number formats, pipe tables, OCR'd tables, "qty x item @ price = amount" and e-mail lists).
Each field gets a confidence: label-matched fields inherit the OCR confidence (or 0.99 for embedded text),
fields inferred from vendor defaults get 0.5, missing fields 0.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from .money import parse_amount, q2

AMT = r"(?<![\d.,])-?(?:\d{1,3}(?:[.,' ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![\d])"
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
CURRENCY_SYMBOLS = {"CA$": "CAD", "C$": "CAD", "US$": "USD", "€": "EUR", "£": "GBP"}


@dataclass
class Line:
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


@dataclass
class Extraction:
    vendor_name: str | None = None
    vendor_email: str | None = None
    tax_ids: list[str] = field(default_factory=list)
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    po_number: str | None = None
    currency: str | None = None
    currency_source: str | None = None
    subtotal: Decimal | None = None
    tax_label: str | None = None
    tax_rate: Decimal | None = None
    tax_amount: Decimal | None = None
    total: Decimal | None = None
    lines: list[Line] = field(default_factory=list)
    confidence: dict[str, float] = field(default_factory=dict)


_TRAIL_NOISE = re.compile(r"(?:\s+(?:[^\w\s]{1,2}|[a-z]))+$")
_LEAD_NOISE = re.compile(r"^(?:[“”\"'‘’]+|[^\w\s(*•\-=+@]{1,2}\s+|[a-z]\.\s+)+")


def clean_line(ln: str) -> str:
    """Remove OCR speckle tokens (stray punctuation, single lowercase letters) at the start and end of a line."""
    ln = ln.strip()
    ln = _TRAIL_NOISE.sub("", ln)
    ln = _LEAD_NOISE.sub("", ln)
    return ln.strip()


def parse_date(s: str) -> date | None:
    s = re.sub(r"(?<=[A-Za-z]):", "", s.strip()).rstrip(".,")
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            pass
    m = re.match(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", s)  # October 6, 2026
    if m and m.group(1).lower() in MONTHS:
        return _safe_date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    m = re.match(r"(\d{1,2})\s+([A-Za-z]+)\.?,?\s+(\d{4})", s)  # 06 October 2026
    if m and m.group(2).lower() in MONTHS:
        return _safe_date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    return None


def _safe_date(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _norm_id(s: str) -> str:
    return re.sub(r"[~–—_]", "-", s).strip(".,:;").upper()


def _last_amount(line: str) -> Decimal | None:
    found = re.findall(AMT, line)
    return parse_amount(found[-1]) if found else None


_LABEL_DATE = [
    ("invoice_date", r"^(?:invoice\s*date|datum\s*/\s*date|date)\s*[:.]?\s*(.+)$"),
    ("due_date", r"^(?:due\s*date|payment\s*due|f[äa]llig\s*/\s*due|due)\s*[:.]?\s*(.+)$"),
]
_INV_NO = [
    r"invoice\s*(?:no\.?|nr\.?|number|#)\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9\-/~–_.]*)",
    r"^subject:\s*invoice\s+([A-Za-z0-9][A-Za-z0-9\-/~–_.]*)",
]


def extract(text: str, ocr_confidence: float | None = None) -> Extraction:
    base = 0.99 if ocr_confidence is None else max(0.0, min(1.0, ocr_confidence / 100))
    ex = Extraction()
    lines = [clean_line(ln) for ln in text.splitlines()]
    nonempty = [ln for ln in lines if ln]
    c = ex.confidence

    # Vendor: "From: Name <email>" for e-mails, else the first header line.
    for ln in nonempty[:5]:
        m = re.match(r"^from:\s*(.+?)\s*<([^>]+)>", ln, re.I)
        if m:
            ex.vendor_name, ex.vendor_email = m.group(1).strip(), m.group(2).strip().lower()
            break
    if not ex.vendor_name and nonempty:
        ex.vendor_name = nonempty[0][:200]
    if ex.vendor_name:
        c["vendor"] = base
    ex.tax_ids = re.findall(r"\b(?:\d{9}RT\d{4}|[A-Z]{2}\d{9}|\d{2}-\d{7})\b", text)

    for pat in _INV_NO:
        for ln in nonempty:
            m = re.search(pat, ln, re.I)
            if m and any(ch.isdigit() for ch in m.group(1)):
                ex.invoice_number = _norm_id(m.group(1))
                c["invoice_number"] = base
                break
        if ex.invoice_number:
            break

    for key, pat in _LABEL_DATE:
        for ln in nonempty:
            m = re.match(pat, ln, re.I)
            if m and (d := parse_date(m.group(1))):
                setattr(ex, key, d)
                c[key] = base
                break

    m = re.search(r"\bP\.?\s?O\.?\s*(?:number|no\.?|#)?\s*[:#]?\s*-?\s*(\d{3,8})\b", text, re.I)
    if not m:
        m = re.search(r"(?:purchase\s*order|your\s*po|bestellung\s*/\s*po)\s*[:#]?\s*[^\d\n]{0,6}(\d{3,8})\b", text, re.I)
    if not m:
        m = re.search(r"\bPO[\s\-:]*([0-9O]{4,8})\b", text)
    if m:
        ex.po_number = "PO-" + m.group(1).replace("O", "0")
        c["po_number"] = base

    # Currency: explicit label > code next to a total > symbol.
    m = re.search(r"(?:currency|w[äa]hrung\s*/\s*currency)\s*[:.]?\s*([A-Za-z]{3})\b", text, re.I)
    if m:
        ex.currency, ex.currency_source = m.group(1).upper(), "label"
    else:
        m = re.search(r"(?:total|amount\.?\s*due|gesamtbetrag)[^\n]*?\b(CAD|USD|EUR|GBP|[A-Z]{3})\b", text, re.I)
        if m and m.group(1).upper() not in ("DUE",):
            ex.currency, ex.currency_source = m.group(1).upper(), "total_line"
        else:
            for sym, code in CURRENCY_SYMBOLS.items():
                if sym in text:
                    ex.currency, ex.currency_source = code, "symbol"
                    break
    if ex.currency:
        c["currency"] = base

    for ln in nonempty:
        low = ln.lower()
        if re.match(r"^(sub-?\s?total|zwischensumme)", low):
            ex.subtotal = _last_amount(ln)
        elif re.match(r"^(gesamtbetrag|total|amount\.?\s*due|balance\s*due)", low):
            ex.total = _last_amount(ln)
        elif re.match(r"^(hst|gst|pst|qst|vat|mwst|ust|sales\s*tax|tax)\b", low) and not re.search(r"registration|no\.|nr\.|id", low):
            amt = _last_amount(ln)
            if amt is not None:
                ex.tax_amount = amt
                ex.tax_label = re.match(r"^([A-Za-z ]+?)\b(?:\s*\(|\s+\d|:)", ln + ":").group(1).strip() if re.match(r"^[A-Za-z]", ln) else None
                pm = re.search(r"(\d{1,2}(?:[.,]\d+)?)\s*%", ln)
                if pm:
                    ex.tax_rate = (parse_amount(pm.group(1)) or Decimal(0)) / 100
    for k in ("subtotal", "tax_amount", "total"):
        if getattr(ex, k) is not None:
            c[k] = base

    ex.lines = parse_lines(nonempty)
    c["lines"] = base if ex.lines else 0.0
    return ex


_CLASSIC = re.compile(rf"^(\d+(?:[.,]\d+)?)\s*[xX×]\s+(.+?)\s*@\s*[-~]?\s*({AMT})\s*=\s*({AMT})$")
_EMAIL = re.compile(rf"^[-*•]\s*(.+?):\s*qty\s*(\d+(?:[.,]\d+)?),\s*unit\s*({AMT}),\s*total\s*({AMT})$", re.I)
_TABLE = re.compile(rf"^(?:\d{{1,3}}\s+)?(.*[A-Za-z].*?)\s+(\d+(?:[.,]\d+)?)\s+({AMT})\s+({AMT})$")
_SKIP = re.compile(r"^(description|pos\.|sub|total|amount|hst|gst|vat|mwst|tax|invoice|date|due|po |purchase)", re.I)


def parse_lines(lines: list[str]) -> list[Line]:
    out: list[Line] = []
    for ln in lines:
        m = _CLASSIC.match(ln)
        if m:
            qty, desc, price, amt = m.group(1), m.group(2), m.group(3), m.group(4)
        elif (m := _EMAIL.match(ln)):
            desc, qty, price, amt = m.groups()
        else:
            flat = re.sub(r"\s*\|\s*", "  ", ln).strip()
            flat = re.sub(r"\s{2,}", " ", flat)
            m = _TABLE.match(flat)
            if not m or _SKIP.match(flat):
                continue
            desc, qty, price, amt = m.groups()
        q, p, a = parse_amount(qty), parse_amount(price), parse_amount(amt)
        if q is None or p is None or a is None:
            continue
        out.append(Line(desc.strip(" |-")[:300], q, p, q2(a)))
    return out
