import type { ApprovalResult, AuditEvent, Evaluation, ExportBatch, IngestResult, InvException, InvoiceDetail, InvoiceSummary, Meta, Metrics, MatchResult, PurchaseOrder, Vendor } from './types'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

const KEY = 'finance_api_key'
export const apiKey = () => sessionStorage.getItem(KEY) ?? ''
export const setApiKey = (k: string) => sessionStorage.setItem(KEY, k)

async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  const headers: Record<string, string> = {}
  if (init.body && !(init.body instanceof FormData)) headers['Content-Type'] = 'application/json'
  if (apiKey()) headers['X-API-Key'] = apiKey()
  let res: Response
  try {
    res = await fetch(path, { ...init, headers: { ...headers, ...(init.headers as Record<string, string>) } })
  } catch {
    throw new ApiError(0, 'Cannot reach the API server. Is the backend running?')
  }
  if (!res.ok) {
    let body: { detail?: string; errors?: { loc: string[]; msg: string }[] } = {}
    try { body = await res.json() } catch { /* non-JSON error */ }
    const extra = body.errors?.length ? ': ' + body.errors.map((e) => `${e.loc.slice(1).join('.')} ${e.msg}`).join('; ') : ''
    throw new ApiError(res.status, (body.detail ?? `Request failed (${res.status})`) + extra)
  }
  return res
}
const request = async <T>(path: string, init: RequestInit = {}) => (await raw(path, init)).json() as Promise<T>
const post = <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })
const qs = (p: Record<string, string | undefined>) => new URLSearchParams(Object.entries(p).filter(([, v]) => v) as [string, string][]).toString()

export const api = {
  meta: () => request<Meta>('/api/meta'),
  metrics: () => request<Metrics>('/api/metrics'),
  evaluation: () => request<Evaluation>('/api/evaluation'),
  invoices: (p: { status?: string; q?: string } = {}) => request<{ items: InvoiceSummary[]; total: number }>(`/api/invoices?limit=500&${qs(p)}`),
  invoice: (id: string | number) => request<InvoiceDetail>(`/api/invoices/${id}`),
  upload: (file: File, uploadedBy: string) => {
    const fd = new FormData(); fd.append('file', file); fd.append('uploaded_by', uploadedBy)
    return request<IngestResult>('/api/invoices', { method: 'POST', body: fd })
  },
  correct: (id: number, body: Record<string, unknown>) => request<InvoiceDetail>(`/api/invoices/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  match: (id: number, body: { actor: string; po_number?: string }) => post<MatchResult>(`/api/invoices/${id}/match`, body),
  exceptions: (p: { status?: string; code?: string } = {}) => request<InvException[]>(`/api/exceptions?${qs(p)}`),
  resolve: (id: number, body: { actor: string; note: string }) => post<InvException>(`/api/exceptions/${id}/resolve`, body),
  decide: (body: { invoice_id: number; decision: 'approved' | 'rejected'; approver: string; comment?: string }) => post<ApprovalResult>('/api/approvals', body),
  exports: () => request<ExportBatch[]>('/api/exports'),
  createExport: (body: { actor: string; idempotency_key?: string }) => post<{ created: boolean; export: ExportBatch }>('/api/exports', body),
  exportCsv: async (id: number) => (await raw(`/api/exports/${id}/csv`)).text(),
  document: async (id: number) => (await raw(`/api/invoices/${id}/document`)).blob(),
  vendors: () => request<Vendor[]>('/api/vendors'),
  purchaseOrders: () => request<PurchaseOrder[]>('/api/purchase-orders'),
  audit: (p: { invoice_id?: string; action?: string } = {}) => request<AuditEvent[]>(`/api/audit?limit=300&${qs(p)}`),
  loadDemo: () => post<{ ingested: number; invoices: number }>('/api/demo/load', { actor: 'Dana Clerk' }),
  resetDemo: () => post<{ status: string }>('/api/demo/reset'),
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = filename; a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
