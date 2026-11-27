import { useState } from 'react'
import { api, saveBlob } from '../api'
import { Empty, ErrorBox, Loading, PageHeader, Section, Spinner, Success } from '../components/ui'
import { useLoad } from '../hooks'
import { dateTime, money, totals } from '../format'

export default function Exports() {
  const { data, error, loading, reload } = useLoad(api.exports)
  const { data: pending, reload: reloadPending } = useLoad(() => api.invoices({ status: 'approved' }), [])
  const [actor, setActor] = useState('Lee Controller')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const [preview, setPreview] = useState<{ id: number; text: string } | null>(null)
  return (
    <div className="space-y-6">
      <PageHeader title="Accounting export" subtitle="Creates a balanced journal CSV (debit expense and recoverable tax, credit accounts payable) for approved invoices. Each invoice is exported once. Every row says payment_status=not_paid: paying vendors stays a separate, human step in the accounting/banking system." />
      <Success message={msg} /><ErrorBox message={err} />
      <Section title="Ready to export" subtitle={pending ? `${pending.items.length} approved invoice(s) not yet exported` : undefined}>
        {pending?.items.length ? (
          <ul className="mb-4 space-y-1 text-sm">{pending.items.map((i) => <li key={i.id}>#{i.id} · {i.vendor_name} · {i.invoice_number} · <span className="font-mono">{money(i.total, i.currency)}</span></li>)}</ul>
        ) : <p className="mb-4 text-sm text-slate-500">No approved invoices are waiting.</p>}
        <form className="flex flex-wrap items-end gap-3" onSubmit={async (e) => {
          e.preventDefault(); setBusy(true); setErr(''); setMsg('')
          try { const r = await api.createExport({ actor }); setMsg(`Export batch #${r.export.id}: ${r.export.invoice_count} invoices, ${r.export.row_count} journal rows.`); await Promise.all([reload(), reloadPending()]) } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
        }}>
          <div><label className="label" htmlFor="ex-actor">Exported by (demo identity)</label><input id="ex-actor" className="input w-56" value={actor} onChange={(e) => setActor(e.target.value)} /></div>
          <button className="btn-primary" disabled={busy || !pending?.items.length} data-testid="create-export">{busy && <Spinner />}Create export batch</button>
        </form>
      </Section>
      {loading && !data ? <Loading /> : error ? <ErrorBox message={error} /> : !data?.length ? <Empty title="No export batches yet">Approve invoices, then create a batch here.</Empty> : (
        <Section title="Export batches">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200" data-testid="export-table">
              <thead><tr><th className="th">Batch</th><th className="th">Created</th><th className="th">By</th><th className="th">Invoices</th><th className="th">Rows</th><th className="th">Totals</th><th className="th">SHA-256</th><th className="th" /></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {data.map((b) => (
                  <tr key={b.id}>
                    <td className="td">#{b.id}</td><td className="td text-xs">{dateTime(b.created_at)}</td><td className="td">{b.created_by}</td><td className="td">{b.invoice_count}</td><td className="td">{b.row_count}</td>
                    <td className="td font-mono text-xs">{totals(b.totals)}</td><td className="td font-mono text-xs">{b.csv_sha256.slice(0, 12)}…</td>
                    <td className="td whitespace-nowrap">
                      <button className="btn-secondary mr-2 px-3 py-1" data-testid={`preview-${b.id}`} onClick={async () => setPreview({ id: b.id, text: await api.exportCsv(b.id) })}>Preview</button>
                      <button className="btn-secondary px-3 py-1" onClick={async () => saveBlob(new Blob([await api.exportCsv(b.id)], { type: 'text/csv' }), `ap-journal-batch-${b.id}.csv`)}>Download CSV</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {preview && <pre className="mt-4 max-h-96 overflow-auto rounded-lg bg-slate-50 p-3 font-mono text-xs" data-testid="csv-preview">{preview.text}</pre>}
        </Section>
      )}
    </div>
  )
}
