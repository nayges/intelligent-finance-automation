"""Exception catalogue and tax rules (policy as data, reviewed in code review)."""
from decimal import Decimal

# Expected tax by vendor jurisdiction. Regions not listed get a warning instead of a hard check.
TAX_RULES: dict[tuple[str, str], tuple[str, Decimal]] = {
    ("CA", "ON"): ("HST", Decimal("0.13")),
    ("CA", "NS"): ("HST", Decimal("0.15")),
    ("CA", "BC"): ("GST", Decimal("0.05")),
    ("CA", "AB"): ("GST", Decimal("0.05")),
    ("GB", "LND"): ("VAT", Decimal("0.20")),
    ("DE", "BE"): ("MwSt", Decimal("0.19")),
    ("US", "WA"): ("Sales tax", Decimal("0")),  # SaaS billed to an out-of-state buyer in the synthetic scenario
}

# code -> (severity, overridable, title)
EXCEPTIONS: dict[str, tuple[str, bool, str]] = {
    "unreadable": ("blocking", False, "Document is unreadable; enter the fields manually or reject"),
    "missing_invoice_number": ("blocking", False, "Invoice number not found"),
    "missing_invoice_date": ("blocking", False, "Invoice date not found"),
    "missing_total": ("blocking", False, "Total not found"),
    "missing_currency": ("blocking", False, "Currency not found"),
    "missing_subtotal": ("blocking", False, "Subtotal not found"),
    "missing_lines": ("blocking", False, "No line items found"),
    "unknown_vendor": ("blocking", False, "Vendor is not in the vendor master"),
    "currency_invalid": ("blocking", False, "Currency is not an accepted ISO code"),
    "currency_mismatch": ("blocking", False, "Invoice currency differs from the PO / vendor currency"),
    "tax_mismatch": ("blocking", False, "Tax amount does not match the expected rate"),
    "total_mismatch": ("blocking", False, "Subtotal + tax does not equal the total"),
    "line_sum_mismatch": ("blocking", False, "Line amounts do not add up to the subtotal (or qty × price ≠ amount)"),
    "duplicate_file": ("blocking", False, "Identical file already received"),
    "duplicate_invoice": ("blocking", False, "Same vendor and invoice number already received"),
    "po_not_found": ("blocking", True, "PO number not found"),
    "po_vendor_mismatch": ("blocking", False, "PO belongs to a different vendor"),
    "po_price_variance": ("blocking", True, "Unit price outside PO tolerance"),
    "po_quantity_exceeded": ("blocking", True, "Quantity exceeds what remains on the PO"),
    "po_line_unmatched": ("blocking", True, "Invoice line has no matching PO line"),
    "possible_duplicate": ("warning", True, "Same vendor and total within the duplicate window"),
    "low_ocr_confidence": ("warning", True, "OCR confidence below threshold: check fields against the document"),
    "tax_rate_unverified": ("warning", True, "No tax rule for the vendor jurisdiction"),
    "due_before_invoice_date": ("warning", True, "Due date is before the invoice date"),
}
