import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Empty, ErrorBox, Loading, PageHeader, Section, StatusBadge } from '../components/ui'
import { useLoad } from '../hooks'
import { dateTime, label } from '../format'

export default function Exceptions() {
  const [status, setStatus] = useState('open')
  const [code, setCode] = useState('')
  const { data, error, loading } = useLoad(() => api.exceptions({ status, code }), [status, code])
  const { data: all } = useLoad(() => api.exceptions({ status: 'open,resolved,overridden' }), [])
  const codes = [...new Set((all ?? []).map((e) => e.code))].sort()
  const counts = (data ?? []).reduce<Record<string, number>>((acc, e) => ({ ...acc, [e.code]: (acc[e.code] ?? 0) + 1 }), {})
  return (
    <div className="space-y-6">
      <PageHeader title="Exception queue" subtitle="Blocking exceptions stop approval until a person corrects the invoice, overrides an overridable check with a written reason, or rejects it. Duplicates, arithmetic, currency and unreadable documents cannot be overridden." />
      <Section title="Filter" actions={
        <div className="flex flex-wrap gap-2">
          <label className="sr-only" htmlFor="ex-status">Status</label>
          <select id="ex-status" className="input w-40" value={status} onChange={(e) => setStatus(e.target.value)} data-testid="exception-status">
            <option value="open">Open</option><option value="overridden">Overridden</option><option value="resolved">Resolved</option><option value="open,resolved,overridden">All</option>
          </select>
          <label className="sr-only" htmlFor="ex-code">Type</label>
          <select id="ex-code" className="input w-56" value={code} onChange={(e) => setCode(e.target.value)}>
            <option value="">All types</option>{codes.map((c) => <option key={c} value={c}>{label(c)}</option>)}
          </select>
        </div>}>
        <div className="flex flex-wrap gap-2">{Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([c, n]) => <span key={c} className="badge bg-slate-100 text-slate-700">{label(c)} · {n}</span>)}</div>
      </Section>
      {loading && !data ? <Loading /> : error ? <ErrorBox message={error} /> : !data?.length ? (
        <Empty title={status === 'open' ? 'No open exceptions' : 'Nothing here'}>Every invoice has passed its checks or been handled.</Empty>
      ) : (
        <Section title={`${data.length} exception(s)`}>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200" data-testid="exception-table">
              <thead><tr><th className="th">Invoice</th><th className="th">Type</th><th className="th">Severity</th><th className="th">Detail</th><th className="th">Status</th><th className="th">Raised</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {data.map((e) => (
                  <tr key={e.id} data-testid="exception-row">
                    <td className="td"><Link className="font-medium text-teal-700 hover:underline" to={`/invoices/${e.invoice_id}`}>#{e.invoice_id}</Link></td>
                    <td className="td"><div className="font-mono text-xs">{e.code}</div><div className="text-xs text-slate-500">{e.overridable ? 'overridable' : 'correct or reject'}</div></td>
                    <td className="td"><StatusBadge status={e.severity} /></td>
                    <td className="td max-w-md">{e.message}{e.resolution_note && <div className="mt-1 text-xs text-slate-500">“{e.resolution_note}” — {e.resolved_by}</div>}</td>
                    <td className="td"><StatusBadge status={e.status} /></td>
                    <td className="td whitespace-nowrap text-xs">{dateTime(e.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>
      )}
    </div>
  )
}
