import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Empty, ErrorBox, Loading, PageHeader, Section, Spinner, StatusBadge, Success } from '../components/ui'
import { useLoad } from '../hooks'
import { label, money, num } from '../format'
import type { Meta } from '../types'

const STATUSES = ['', 'needs_review', 'ready_for_approval', 'partially_approved', 'approved', 'exported', 'rejected']

export default function Invoices({ meta }: { meta: Meta | null }) {
  const [status, setStatus] = useState('')
  const [q, setQ] = useState('')
  const [query, setQuery] = useState('')
  const { data, error, loading, reload } = useLoad(() => api.invoices({ status, q: query }), [status, query])
  const [file, setFile] = useState<File | null>(null)
  const [who, setWho] = useState('Dana Clerk')
  const [busy, setBusy] = useState('')
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const nav = useNavigate()

  const run = async (name: string, fn: () => Promise<void>) => {
    setBusy(name); setErr(''); setMsg('')
    try { await fn() } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const onUpload = (e: FormEvent) => {
    e.preventDefault()
    if (!file) { setErr('Choose a PDF, PNG, JPEG, TIFF or text file first.'); return }
    run('upload', async () => {
      const r = await api.upload(file, who)
      nav(`/invoices/${r.invoice.id}`)
    })
  }
  return (
    <div className="space-y-6">
      <PageHeader title="Invoice inbox" subtitle="Every document goes through text extraction (embedded PDF text, or Tesseract OCR for scans), field extraction, validation, duplicate checks and PO matching. Nothing is approved automatically." />
      <ErrorBox message={err} />
      <Success message={msg} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Upload an invoice" subtitle="PDF, PNG, JPEG, TIFF or UTF-8 text, up to 10 MB">
          <form onSubmit={onUpload} className="space-y-3" aria-label="Upload invoice">
            <div><label className="label" htmlFor="file">Invoice document</label><input id="file" data-testid="file-input" type="file" accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.txt" className="input" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
            {meta?.demo !== false && <div><label className="label" htmlFor="who">Uploaded by (demo identity)</label><input id="who" className="input" value={who} onChange={(e) => setWho(e.target.value)} /></div>}
            <button className="btn-primary" disabled={!!busy} data-testid="upload-button">{busy === 'upload' && <Spinner />}Upload and process</button>
          </form>
        </Section>
        {meta?.demo && (
          <Section title="Demo data" subtitle="50 synthetic invoices: 5 layouts, scans, duplicates, PO mismatches, tax/total errors, unreadable pages">
            <div className="flex flex-wrap gap-2">
              <button className="btn-primary" data-testid="load-demo" disabled={!!busy} onClick={() => run('load', async () => { const r = await api.loadDemo(); setMsg(`Ingested ${r.ingested} synthetic invoices (${r.invoices} in total).`); await reload() })}>{busy === 'load' && <Spinner />}Load 50 synthetic invoices</button>
              <button className="btn-danger" data-testid="reset-demo" disabled={!!busy} onClick={() => { if (confirm('Delete all demo data, including the audit trail?')) run('reset', async () => { await api.resetDemo(); setMsg('Demo data deleted.'); await reload() }) }}>Reset demo</button>
            </div>
            <p className="mt-3 text-xs text-slate-500">Loading runs real OCR on 13 scanned documents and takes a few seconds.</p>
          </Section>
        )}
      </div>
      <Section title="Invoices" subtitle={data ? `${num(data.total)} shown` : undefined} actions={
        <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setQuery(q) }}>
          <label className="sr-only" htmlFor="status">Status</label>
          <select id="status" data-testid="status-filter" className="input w-48" value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUSES.map((s) => <option key={s} value={s}>{s ? label(s) : 'All statuses'}</option>)}
          </select>
          <label className="sr-only" htmlFor="q">Search</label>
          <input id="q" className="input w-56" placeholder="Vendor, number, PO, file…" value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn-secondary">Search</button>
        </form>}>
        {loading && !data ? <Loading /> : error ? <ErrorBox message={error} /> : !data?.items.length ? (
          <Empty title="No invoices match">Upload a document or load the synthetic demo invoices.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200" data-testid="invoice-table">
              <thead><tr><th className="th">#</th><th className="th">Vendor</th><th className="th">Invoice no.</th><th className="th">PO</th><th className="th text-right">Total</th><th className="th">Source</th><th className="th">Match</th><th className="th">Exceptions</th><th className="th">Status</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((i) => (
                  <tr key={i.id} className="hover:bg-slate-50" data-testid="invoice-row">
                    <td className="td"><Link className="font-medium text-teal-700 hover:underline" to={`/invoices/${i.id}`}>{i.id}</Link></td>
                    <td className="td">{i.vendor_name ?? <span className="text-rose-700">{i.vendor_name_raw ?? 'unknown'}</span>}</td>
                    <td className="td font-mono text-xs">{i.invoice_number ?? '—'}</td>
                    <td className="td font-mono text-xs">{i.po_number ?? '—'}</td>
                    <td className="td whitespace-nowrap text-right font-mono">{money(i.total, i.currency)}</td>
                    <td className="td text-xs"><div className="max-w-[12rem] truncate" title={i.source_filename}>{i.source_filename}</div><div className="text-slate-500">{label(i.extraction_method)}{i.ocr_confidence !== null && ` · ${Math.round(i.ocr_confidence)}%`}</div></td>
                    <td className="td">{i.match_status ? <StatusBadge status={i.match_status} /> : '—'}</td>
                    <td className="td">{i.blocking_open ? <span className="badge bg-rose-100 text-rose-800">{i.blocking_open} blocking</span> : i.open_exceptions ? <span className="badge bg-amber-100 text-amber-800">{i.open_exceptions} warning</span> : <span className="text-slate-400">none</span>}</td>
                    <td className="td"><StatusBadge status={i.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  )
}
