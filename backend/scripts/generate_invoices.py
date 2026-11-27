"""Generate the synthetic AP demo data (deterministic): master data, 50 invoices in five layouts, ground truth.

    python backend/scripts/generate_invoices.py      (needs reportlab, pillow, poppler-utils `pdftoppm`)

Outputs in sample-data/:
* master_data.json            fictional vendors and purchase orders
* invoices/*.pdf|png|txt      50 invoice documents (text PDFs, scanned images, image-only PDFs, e-mail text, EU format)
* invoices/ground_truth.json  the fields printed on each document and the expected processing outcome
All companies are fictional. The buyer is "Northwind Flow Inc." (fictional).
"""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import tempfile
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[2] / "sample-data"
OUT = ROOT / "invoices"
SEED = 20261127
C = Decimal("0.01")

VENDORS = [
    {"code": "V-QOS", "name": "Quillon Office Supply Inc.", "country": "CA", "region": "ON", "currency": "CAD", "tax_id": "812345671RT0001", "gl_account": "6100", "email": "billing@quillon-office.example"},
    {"code": "V-BLL", "name": "Brisklane Logistics Ltd.", "country": "CA", "region": "BC", "currency": "CAD", "tax_id": "823456782RT0001", "gl_account": "6400", "email": "ar@brisklane-logistics.example"},
    {"code": "V-TWS", "name": "Tidewell Software LLC", "country": "US", "region": "WA", "currency": "USD", "tax_id": "91-1234567", "gl_account": "6500", "email": "invoices@tidewell-software.example"},
    {"code": "V-KFC", "name": "Kestrelby Facilities Corp.", "country": "CA", "region": "AB", "currency": "CAD", "tax_id": "834567893RT0001", "gl_account": "6200", "email": "accounts@kestrelby-facilities.example"},
    {"code": "V-MPD", "name": "Marlowe Print & Design GmbH", "country": "DE", "region": "BE", "currency": "EUR", "tax_id": "DE123456789", "gl_account": "6300", "email": "rechnung@marlowe-print.example"},
    {"code": "V-FCL", "name": "Fennick Consulting Ltd", "country": "GB", "region": "LND", "currency": "GBP", "tax_id": "GB123456789", "gl_account": "6600", "email": "finance@fennick-consulting.example"},
]
TAX = {("CA", "ON"): ("HST", Decimal("0.13")), ("CA", "BC"): ("GST", Decimal("0.05")), ("CA", "AB"): ("GST", Decimal("0.05")),
       ("US", "WA"): ("Sales tax", Decimal("0")), ("DE", "BE"): ("MwSt", Decimal("0.19")), ("GB", "LND"): ("VAT", Decimal("0.20"))}
ITEMS = {
    "V-QOS": [("Copy paper, case of 10 reams", "54.90"), ("Toner cartridge TN-660", "89.50"), ("Ergonomic chair", "312.00"), ("Whiteboard markers, box", "14.25")],
    "V-BLL": [("Freight Vancouver-Toronto pallet", "640.00"), ("Fuel surcharge", "48.75"), ("Liftgate delivery", "95.00")],
    "V-TWS": [("Workflow Cloud licence, monthly seat", "42.00"), ("Premium support, monthly", "350.00"), ("Onboarding workshop", "1200.00")],
    "V-KFC": [("Office cleaning, monthly", "1450.00"), ("HVAC filter replacement", "275.00"), ("After-hours security patrol", "380.00")],
    "V-MPD": [("Trade show banner 3x2m", "420.00"), ("Brochures A4, 1000 pcs", "615.50"), ("Design hours", "85.00")],
    "V-FCL": [("Process review workshop (day rate)", "1800.00"), ("Advisory hours", "175.00")],
}
LAYOUT_BY_VENDOR = {"V-QOS": "modern", "V-BLL": "classic", "V-TWS": "email", "V-KFC": "modern", "V-MPD": "eu", "V-FCL": "classic"}


def q(x) -> Decimal:
    return Decimal(x).quantize(C, rounding=ROUND_HALF_UP)


def money(x: Decimal, eu: bool = False) -> str:
    s = f"{x:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") if eu else s


def build_master(rng):
    pos = []
    n = 1001
    for _ in range(8):
        for v in VENDORS:
            lines = []
            for ln, (desc, price) in enumerate(rng.sample(ITEMS[v["code"]], k=min(len(ITEMS[v["code"]]), rng.choice([1, 2, 2, 3]))), 1):
                lines.append({"line_no": ln, "description": desc, "quantity": str(rng.choice([1, 2, 3, 4, 5, 10])), "unit_price": price})
            pos.append({"po_number": f"PO-{n}", "vendor_code": v["code"], "currency": v["currency"], "issued_on": "2026-09-15", "lines": lines})
            n += 1
    return {"buyer": "Northwind Flow Inc. (fictional)", "vendors": VENDORS, "purchase_orders": pos}


def invoice_from_po(po, vendor, number, inv_date, *, qty_factor=1, price_bump=Decimal("0"), tax_error=Decimal("0"),
                    total_error=Decimal("0"), line_error=Decimal("0"), currency=None):
    lines = []
    for l in po["lines"]:
        qty = Decimal(l["quantity"]) * qty_factor
        price = q(Decimal(l["unit_price"]) * (1 + price_bump))
        lines.append({"description": l["description"], "quantity": format(qty.normalize(), "f"), "unit_price": str(price), "amount": str(q(qty * price))})
    if line_error:
        lines[0]["amount"] = str(q(Decimal(lines[0]["amount"]) + line_error))
    subtotal = q(sum(Decimal(l["quantity"]) * Decimal(l["unit_price"]) for l in lines))
    tax_label, rate = TAX[(vendor["country"], vendor["region"])]
    tax = q(subtotal * rate) + tax_error
    total = subtotal + tax + total_error
    return {"vendor_name": vendor["name"], "invoice_number": number, "invoice_date": inv_date.isoformat(),
            "due_date": (inv_date + timedelta(days=30)).isoformat(), "po_number": po["po_number"], "currency": currency or vendor["currency"],
            "subtotal": str(subtotal), "tax_label": tax_label, "tax_rate": str(rate), "tax_amount": str(tax), "total": str(total),
            "lines": lines, "line_items_sum": str(q(sum(Decimal(l["amount"]) for l in lines)))}


# ---------------------------------------------------------------- renderers
def text_lines(inv, vendor, layout):
    eu = layout == "eu"
    m = lambda k: money(Decimal(inv[k]), eu)  # noqa: E731
    d = date.fromisoformat(inv["invoice_date"])
    dd = date.fromisoformat(inv["due_date"])
    rate_pct = f"{Decimal(inv['tax_rate']) * 100:.0f}%"
    if layout == "modern":
        out = [vendor["name"], f"GST/HST No. {vendor['tax_id']}", "", "INVOICE", f"Invoice No: {inv['invoice_number']}",
               f"Invoice Date: {d.isoformat()}", f"Due Date: {dd.isoformat()}", f"PO Number: {inv['po_number']}", "Bill To: Northwind Flow Inc.", "",
               "Description | Qty | Unit Price | Amount"]
        out += [f"{l['description']} | {l['quantity']} | {money(Decimal(l['unit_price']))} | {money(Decimal(l['amount']))}" for l in inv["lines"]]
        out += ["", f"Subtotal: {m('subtotal')}", f"{inv['tax_label']} ({rate_pct}): {m('tax_amount')}", f"Total {inv['currency']}: {m('total')}"]
    elif layout == "classic":
        out = [vendor["name"].upper(), f"Tax registration: {vendor['tax_id']}", "", f"Invoice # {inv['invoice_number']}",
               f"Date: {d.strftime('%B')} {d.day}, {d.year}", "Terms: Net 30", f"Payment due: {dd.strftime('%B')} {dd.day}, {dd.year}",
               f"Purchase Order: {inv['po_number']}", f"Currency: {inv['currency']}", ""]
        out += [f"{l['quantity']} x {l['description']} @ {money(Decimal(l['unit_price']))} = {money(Decimal(l['amount']))}" for l in inv["lines"]]
        out += ["", f"Sub-total {m('subtotal')}", f"{inv['tax_label']} {rate_pct} {m('tax_amount')}", f"Amount Due ({inv['currency']}) {m('total')}"]
    elif layout == "email":
        out = [f"From: {vendor['name']} <{vendor['email']}>", "To: ap@northwind-flow.example", f"Subject: Invoice {inv['invoice_number']}", "",
               "Hello Accounts Payable,", "", "Please find our invoice details below.", "",
               f"Invoice number: {inv['invoice_number']}", f"Invoice date: {d.strftime('%d %B %Y')}", f"Due: {dd.strftime('%d %B %Y')}",
               f"Your PO: {inv['po_number']}", ""]
        out += [f"- {l['description']}: qty {l['quantity']}, unit {money(Decimal(l['unit_price']))}, total {money(Decimal(l['amount']))}" for l in inv["lines"]]
        out += ["", f"Subtotal: {inv['currency']} {m('subtotal')}", f"{inv['tax_label']} ({rate_pct}): {inv['currency']} {m('tax_amount')}",
                f"Total due: {inv['currency']} {m('total')}", "", "Thank you,", vendor["name"]]
    else:  # eu
        out = [vendor["name"], f"USt-IdNr. {vendor['tax_id']}", "", f"Rechnung / Invoice Nr.: {inv['invoice_number']}",
               f"Datum / Date: {d.strftime('%d.%m.%Y')}", f"Fällig / Due: {dd.strftime('%d.%m.%Y')}", f"Bestellung / PO: {inv['po_number']}",
               f"Währung / Currency: {inv['currency']}", "", "Pos. | Beschreibung | Menge | Preis | Betrag"]
        out += [f"{i} | {l['description']} | {l['quantity']} | {money(Decimal(l['unit_price']), True)} | {money(Decimal(l['amount']), True)}"
                for i, l in enumerate(inv["lines"], 1)]
        out += ["", f"Zwischensumme / Subtotal: {m('subtotal')} EUR", f"MwSt {rate_pct}: {m('tax_amount')} EUR", f"Gesamtbetrag / Total: {m('total')} EUR"]
    return out


def write_pdf(path: Path, lines, layout):
    c = canvas.Canvas(str(path), pagesize=LETTER, invariant=1)  # invariant: byte-identical output per run
    w, h = LETTER
    y = h - 60
    for i, line in enumerate(lines):
        if i == 0:
            c.setFont("Helvetica-Bold", 16 if layout == "modern" else 13)
        elif line in ("INVOICE",):
            c.setFont("Helvetica-Bold", 20)
        else:
            c.setFont("Courier" if layout == "classic" else "Helvetica", 10)
        if layout == "modern" and " | " in line:
            for x, cell in zip((50, 330, 400, 490), line.split(" | ")):
                c.drawString(x, y, cell)
        else:
            c.drawString(50, y, line)
        y -= 18 if line == "INVOICE" else 14
    c.showPage()
    c.save()


def scan(pdf: Path, out: Path, rng, *, unreadable=False, as_pdf=False):
    tmp = Path(tempfile.mkdtemp())
    subprocess.run(["pdftoppm", "-r", "150", "-png", "-singlefile", str(pdf), str(tmp / "p")], check=True)
    img = Image.open(tmp / "p.png").convert("L")
    if unreadable:
        img = img.resize((img.width // 12, img.height // 12)).resize(img.size).filter(ImageFilter.GaussianBlur(6))
    img = img.rotate(rng.uniform(-1.2, 1.2), expand=False, fillcolor=255)
    draw = ImageDraw.Draw(img)
    for _ in range(1500 if not unreadable else 20000):
        x, y = rng.randrange(img.width), rng.randrange(img.height)
        draw.point((x, y), fill=rng.choice([0, 90, 160]))
    if as_pdf:
        img.convert("RGB").save(out, "PDF", resolution=150)
    else:
        img.save(out, optimize=True)
    shutil.rmtree(tmp)


def main():
    global ROOT, OUT
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED, help="different seeds give different POs, quantities, noise and rotation")
    ap.add_argument("--out", type=Path, default=None, help="output folder (default sample-data/); used for robustness variants")
    args = ap.parse_args()
    if args.out:
        ROOT, OUT = args.out, args.out / "invoices"
        ROOT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    master = build_master(rng)
    (ROOT / "master_data.json").write_text(json.dumps(master, indent=2) + "\n", encoding="utf-8")
    vendors = {v["code"]: v for v in VENDORS}
    pos = master["purchase_orders"]
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*"):
        f.unlink()
    truth = []
    seq = [0]

    def emit(inv, vendor, layout, *, scanned=None, expected, label, raw_lines=None):
        seq[0] += 1
        stem = f"INV{seq[0]:03d}-{vendor['code'][2:].lower()}-{label}"
        lines = raw_lines or text_lines(inv, vendor, layout)
        if layout == "email" and not scanned:
            name = stem + ".txt"
            (OUT / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            pdf = OUT / (stem + ".pdf")
            write_pdf(pdf, lines, layout)
            name = pdf.name
            if scanned:
                name = stem + (".pdf" if scanned == "pdf" else ".png")
                tmp_pdf = pdf.with_suffix(".src.pdf")
                pdf.rename(tmp_pdf)
                scan(tmp_pdf, OUT / name, rng, unreadable=expected.get("readable") is False, as_pdf=scanned == "pdf")
                tmp_pdf.unlink()
        truth.append({"file": name, "layout": layout + (f"/scanned-{scanned}" if scanned else ""), "fields": inv, "expected": expected})
        return name

    ok = {"match_status": "matched", "exceptions": [], "duplicate": False, "readable": True}
    start = date(2026, 10, 1)
    used = set()
    # 28 clean invoices: one per PO for the first 28 POs; 10 of them scanned (7 PNG, 3 image-only PDF).
    scanned_idx = {2: "png", 5: "png", 8: "pdf", 11: "png", 14: "png", 17: "pdf", 20: "png", 23: "png", 26: "pdf", 27: "png"}
    clean_names = []
    for i, po in enumerate(pos[:28]):
        v = vendors[po["vendor_code"]]
        num = f"{v['code'][2:]}-{2026}{i + 100:04d}"
        inv = invoice_from_po(po, v, num, start + timedelta(days=i % 20))
        used.add(po["po_number"])
        layout = LAYOUT_BY_VENDOR[v["code"]]
        sc = scanned_idx.get(i)
        if sc and layout == "email":
            layout = "classic"
        clean_names.append((emit(inv, v, layout, scanned=sc, expected=dict(ok), label="clean"), inv, v, layout))
    # 4 duplicates: 2 identical re-sent files, 2 same vendor + number in a different layout.
    for k in (0, 3):
        name, inv, v, layout = clean_names[k]
        seq[0] += 1
        dup = f"INV{seq[0]:03d}-{v['code'][2:].lower()}-resent{Path(name).suffix}"
        shutil.copy(OUT / name, OUT / dup)
        truth.append({"file": dup, "layout": "identical copy", "fields": inv, "expected": {"match_status": None, "exceptions": ["duplicate_file"], "duplicate": True, "readable": True}})
    for k in (1, 6):
        name, inv, v, layout = clean_names[k]
        other = "classic" if layout != "classic" else "modern"
        emit(inv, v, other, expected={"match_status": None, "exceptions": ["duplicate_invoice"], "duplicate": True, "readable": True}, label="dup")
    spare = [p for p in pos if p["po_number"] not in used]
    # PO mismatches: 3 price, 2 quantity over PO, 1 unknown PO.
    for k, po in enumerate(spare[:2]):
        v = vendors[po["vendor_code"]]
        inv = invoice_from_po(po, v, f"{v['code'][2:]}-P{k}771", start + timedelta(days=21 + k), price_bump=Decimal("0.08"))
        emit(inv, v, LAYOUT_BY_VENDOR[v["code"]], expected={"match_status": "mismatch", "exceptions": ["po_price_variance"], "duplicate": False, "readable": True}, label="price")
    po = spare[13]
    v = vendors[po["vendor_code"]]
    inv = invoice_from_po(po, v, f"{v['code'][2:]}-P2771", start + timedelta(days=23), price_bump=Decimal("0.05"))
    emit(inv, v, "modern", scanned="png", expected={"match_status": "mismatch", "exceptions": ["po_price_variance"], "duplicate": False, "readable": True}, label="price")
    for k, po in enumerate(spare[2:4]):
        v = vendors[po["vendor_code"]]
        inv = invoice_from_po(po, v, f"{v['code'][2:]}-Q{k}552", start + timedelta(days=24 + k), qty_factor=2)
        emit(inv, v, LAYOUT_BY_VENDOR[v["code"]], expected={"match_status": "mismatch", "exceptions": ["po_quantity_exceeded"], "duplicate": False, "readable": True}, label="qty")
    v = vendors["V-QOS"]
    fake_po = {"po_number": "PO-9999", "lines": [{"description": "Copy paper, case of 10 reams", "quantity": "3", "unit_price": "54.90"}]}
    emit(invoice_from_po(fake_po, v, "QOS-20269001", start + timedelta(days=12)), v, "modern",
         expected={"match_status": "no_po", "exceptions": ["po_not_found"], "duplicate": False, "readable": True}, label="nopo")
    # Arithmetic errors: 3 wrong tax, 2 wrong total, 1 line amount error.
    for k, po in enumerate(spare[4:7]):
        v = vendors[po["vendor_code"]]
        inv = invoice_from_po(po, v, f"{v['code'][2:]}-T{k}310", start + timedelta(days=5 + k), tax_error=Decimal("7.40"))
        exp = ["tax_mismatch"]
        emit(inv, v, LAYOUT_BY_VENDOR[v["code"]], expected={"match_status": "matched", "exceptions": exp, "duplicate": False, "readable": True}, label="tax")
    for k, po in enumerate(spare[7:9]):
        v = vendors[po["vendor_code"]]
        inv = invoice_from_po(po, v, f"{v['code'][2:]}-S{k}420", start + timedelta(days=8 + k), total_error=Decimal("100.00"))
        emit(inv, v, LAYOUT_BY_VENDOR[v["code"]], expected={"match_status": "matched", "exceptions": ["total_mismatch"], "duplicate": False, "readable": True}, label="total")
    po = spare[9]
    v = vendors[po["vendor_code"]]
    inv = invoice_from_po(po, v, f"{v['code'][2:]}-L0130", start + timedelta(days=9), line_error=Decimal("10.00"))
    emit(inv, v, LAYOUT_BY_VENDOR[v["code"]], expected={"match_status": "matched", "exceptions": ["line_sum_mismatch"], "duplicate": False, "readable": True}, label="lines")
    # Currency issues: invoice currency differs from PO (USD vendor billing CAD); unsupported currency code.
    po = spare[10]
    v = vendors[po["vendor_code"]]
    inv = invoice_from_po(po, v, f"{v['code'][2:]}-C0001", start + timedelta(days=10), currency="CAD" if v["currency"] != "CAD" else "USD")
    emit(inv, v, "classic", expected={"match_status": "mismatch", "exceptions": ["currency_mismatch"], "duplicate": False, "readable": True}, label="ccy")
    po = spare[11]
    v = vendors[po["vendor_code"]]
    inv = invoice_from_po(po, v, f"{v['code'][2:]}-C0002", start + timedelta(days=11), currency="XAU")
    emit(inv, v, "classic", expected={"match_status": "mismatch", "exceptions": ["currency_invalid"], "duplicate": False, "readable": True}, label="ccy")
    # Unreadable: 2 heavily degraded scans.
    for k in range(2):
        po = pos[k]
        v = vendors[po["vendor_code"]]
        inv = invoice_from_po(po, v, f"{v['code'][2:]}-U{k}000", start + timedelta(days=15))
        emit(inv, v, "modern", scanned="png", expected={"match_status": None, "exceptions": ["unreadable"], "duplicate": False, "readable": False}, label="unreadable")
    # Unknown vendor.
    unknown = {"code": "V-XNV", "name": "Zephyra Catering Co.", "country": "CA", "region": "ON", "currency": "CAD", "tax_id": "899999999RT0001", "email": "x@zephyra.example"}
    fake_po = {"po_number": "PO-1003", "lines": [{"description": "Team lunch catering", "quantity": "1", "unit_price": "480.00"}]}
    emit(invoice_from_po(fake_po, unknown, "ZC-5521", start + timedelta(days=13)), unknown, "modern",
         expected={"match_status": "mismatch", "exceptions": ["unknown_vendor"], "duplicate": False, "readable": True}, label="vendor")
    # Missing invoice number (classic layout without the number line).
    po = spare[12]
    v = vendors[po["vendor_code"]]
    inv = invoice_from_po(po, v, "", start + timedelta(days=14))
    lines = [ln for ln in text_lines(inv, v, "classic") if not ln.startswith("Invoice #")]
    emit(inv, v, "classic", expected={"match_status": "matched", "exceptions": ["missing_invoice_number"], "duplicate": False, "readable": True}, label="nonum", raw_lines=lines)

    assert len(truth) == 50, len(truth)
    (OUT / "ground_truth.json").write_text(json.dumps({"_note": "Synthetic. Fields are exactly what is printed on each document.",
                                                      "invoices": truth}, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(truth)} invoices, {len(pos)} purchase orders, {len(VENDORS)} vendors")


if __name__ == "__main__":
    main()
