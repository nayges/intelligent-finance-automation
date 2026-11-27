import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Empty, ErrorBox, Loading, PageHeader, Section } from '../components/ui'
import { useLoad } from '../hooks'
import { dateTime } from '../format'

export default function Audit() {
  const [action, setAction] = useState('')
  const { data, error, loading } = useLoad(() => api.audit({ action }), [action])
  return (
    <div className="space-y-6">
      <PageHeader title="Audit trail" subtitle="Append-only: a PostgreSQL trigger rejects UPDATE and DELETE on audit rows. Showing the latest 300 events." />
      <Section title="Events" actions={
        <select aria-label="Filter by action" className="input w-56" value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">All actions</option>{['invoice.', 'exception.', 'approval.', 'export.', 'vendor.'].map((a) => <option key={a} value={a}>{a}*</option>)}
        </select>}>
        {loading && !data ? <Loading /> : error ? <ErrorBox message={error} /> : !data?.length ? <Empty title="No events yet" /> : (
          <div className="overflow-x-auto"><table className="min-w-full divide-y divide-slate-200" data-testid="audit-table">
            <thead><tr><th className="th">When</th><th className="th">Actor</th><th className="th">Action</th><th className="th">Invoice</th><th className="th">Details</th></tr></thead>
            <tbody className="divide-y divide-slate-100">{data.map((a) => (
              <tr key={a.id}><td className="td whitespace-nowrap text-xs">{dateTime(a.at)}</td><td className="td">{a.actor}</td><td className="td font-mono text-xs">{a.action}</td>
                <td className="td">{a.invoice_id ? <Link className="text-teal-700 hover:underline" to={`/invoices/${a.invoice_id}`}>#{a.invoice_id}</Link> : '—'}</td>
                <td className="td max-w-lg break-all font-mono text-xs text-slate-500">{JSON.stringify(a.details)}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </Section>
    </div>
  )
}
