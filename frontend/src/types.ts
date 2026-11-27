export type Money = string | null

export interface Meta {
  app: string; version: string; mode: 'demo' | 'production'; demo: boolean
  ocr: { tesseract: boolean; pdftoppm: boolean; min_confidence: number }
  policy: { currencies: string[]; price_tolerance: string; second_approval_threshold: string; duplicate_window_days: number }
  payments: string
  exception_catalogue: Record<string, { severity: string; overridable: boolean; title: string }>
}

export interface LineItem { id: number; line_no: number; description: string; quantity: string; unit_price: string; amount: string; po_line_id: number | null }
export interface InvException {
  id: number; invoice_id: number; code: string; severity: 'blocking' | 'warning'; message: string; status: 'open' | 'resolved' | 'overridden'
  resolved_by: string | null; resolution_note: string | null; resolved_at: string | null; created_at: string; overridable: boolean; title: string
}
export interface Approval { id: number; invoice_id: number; approver: string; decision: 'approved' | 'rejected'; level: number; comment: string | null; amount_snapshot: Money; created_at: string }
export interface MatchLine {
  line_no: number; description: string; invoice_qty: string; invoice_price: string; status: string; similarity?: number
  po_line_no?: number; po_price?: string; price_variance?: string; price_variance_pct?: string; tolerance?: string; po_qty?: string; remaining_qty?: string
  price_ok?: boolean; qty_ok?: boolean
}
export interface MatchResult { id: number; invoice_id: number; po_id: number | null; status: string; details: { po_number?: string; po_currency?: string; reason?: string; tolerance?: string; lines?: MatchLine[] }; triggered_by: string; created_at: string }

export interface InvoiceSummary {
  id: number; source_filename: string; source_channel: string; extraction_method: string; ocr_confidence: number | null
  vendor_id: number | null; vendor_name: string | null; vendor_name_raw: string | null; invoice_number: string | null
  invoice_date: string | null; due_date: string | null; po_number: string | null; currency: string | null; total: Money
  status: string; duplicate_of_id: number | null; open_exceptions: number; blocking_open: number; match_status: string | null
  approvals_required: number; approvals_count: number; created_at: string
}
export interface InvoiceDetail extends InvoiceSummary {
  content_type: string; file_sha256: string; page_count: number; raw_text: string; subtotal: Money; tax_label: string | null; tax_rate: string | null
  tax_amount: Money; field_confidence: Record<string, unknown>; extracted: Record<string, unknown>; uploaded_by: string; corrected_by: string[]
  processing_ms: number | null; export_batch_id: number | null; lines: LineItem[]; exceptions: InvException[]; approvals: Approval[]; match: MatchResult | null
}
export interface IngestResult { created: boolean; invoice: InvoiceDetail }
export interface ApprovalResult { created: boolean; approval: Approval; invoice_status: string; approvals_required: number; approvals_count: number }
export interface ExportBatch { id: number; created_by: string; invoice_count: number; row_count: number; totals: Record<string, string>; csv_sha256: string; created_at: string }
export interface Vendor { id: number; code: string; name: string; tax_id: string | null; country: string; region: string | null; currency: string; gl_account: string; email: string | null }
export interface PurchaseOrder { id: number; po_number: string; vendor_id: number; currency: string; issued_on: string | null; status: string; lines: { id: number; line_no: number; description: string; quantity: string; unit_price: string }[] }
export interface AuditEvent { id: number; at: string; actor: string; action: string; entity_type: string; entity_id: number | null; invoice_id: number | null; details: Record<string, unknown> }

export interface Metrics {
  invoices: number; by_status: Record<string, number>; by_extraction_method: Record<string, number>; exception_rate: number | null
  invoices_with_blocking_exceptions: number; open_exceptions: number; open_exceptions_by_code: Record<string, number>
  overridden_exceptions_by_code: Record<string, number>; touchless_rate: number | null
  processing_ms: { median: number | null; p95: number | null; max: number | null; n: number }
  amounts: Record<'awaiting_approval' | 'approved_not_exported' | 'exported' | 'in_review' | 'duplicates_flagged', Record<string, string>>
  duplicates_flagged: number; approval_cycle_hours_median: number | null
  labor_capacity: { kind: string; hours: number; value_at_hourly_cost: string; formula: string; assumptions: Record<string, number>; cash_savings: null; note: string }
  payments_made: number
}

export interface Evaluation {
  available: boolean; reason?: string; sample_size: number; evaluated: number; missing_from_run: string[]; method: string
  field_accuracy: Record<string, number>; field_accuracy_overall: number | null; fields_evaluated: number
  field_errors: { file: string; field: string; expected: unknown; extracted: unknown }[]
  match: { true_positive: number; false_positive: number; false_negative: number; precision: number | null; recall: number | null }
  expected_exception_recall: Record<string, number>; clean_invoices_flagged: { file: string; raised: string[] }[]
  duplicates: { true_positive: number; false_positive: number; false_negative: number }
  unreadable: { true_positive: number; false_positive: number; false_negative: number }
  exception_rate: { observed: number; expected_by_design: number }
  processing_ms_median_by_method: Record<string, number>; limitations: string[]
}
