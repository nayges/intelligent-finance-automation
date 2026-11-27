# 5-minute demo script

Setup once: `python -m app.seed` (or **Settings → Load demo data**), API on :8120, UI on :5220. All data is synthetic.

| Time | Do | Say |
| --- | --- | --- |
| 0:00 | **Dashboard** | "50 synthetic invoices just went through OCR, validation and PO matching. 54 % are touchless; the rest are in the exception queue. Nothing here has been paid — the system can't pay." Point at *labour capacity — estimate, not cash savings*. |
| 0:45 | **Invoices** → filter *needs review* → open a scanned invoice (extraction method *image_ocr*) | "This one was a PNG. The OCR text is on the right, fields carry confidence badges, and the original document is one click away." |
| 1:30 | Open the **price-variance** invoice | "Line 1: unit price 91.80 vs PO 85.00, tolerance ±0.85 — outside the 1 % tolerance. I can correct it, or a controller can override with a written reason, or reject it." Override with a reason. |
| 2:15 | Open a **duplicate** (invoice number BLL-20260101, first received as invoice #2) | "Same vendor, same invoice number. Duplicates can't be overridden — only rejected." Reject with a reason. |
| 2:45 | **Approvals** | Approve a small invoice as *omar* (demo names are typed, not authenticated). Try a > 5,000 invoice: one approval moves it to *partially approved*; *omar* again is refused; *lee* completes it. Try approving as the uploader — refused (separation of duties). |
| 3:30 | **Exports** | Export approved invoices. Show the CSV preview: debits = credits, `payment_status=not_paid`. Export again — nothing is exported twice. |
| 4:10 | **Evaluation** | "Field accuracy 99.6 %, match precision 100 % on this synthetic set — and on regenerated variants extraction drops to ~97 %. These are tuned numbers on fake invoices; a real pilot is needed." |
| 4:40 | **Audit** | "Every step is an append-only event; the database rejects updates and deletes." |
