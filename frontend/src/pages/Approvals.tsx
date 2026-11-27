import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Empty, ErrorBox, Loading, PageHeader, Section, Spinner, StatusBadge, Success } from '../components/ui'
import { useLoad } from '../hooks'
import { label, money } from '../format'

export default function Approvals() {
  const { data, error, loading, reload } = useLoad(() => api.invoices({ status: 'ready_for_approval,partially_approved' }), [])
  const [approver, setApprover] = useState('Omar Approver')
  const [busy, setBusy] = useState<number | null>(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const approve = async (id: number) => {
    setBusy(id); setErr(''); setMsg('')
    try {
      const r = await api.decide({ invoice_id: id, decision: 'approved', approver })
      setMsg(`Invoice #${id}: ${r.created ? 'approval recorded' : 'already approved by you'} (${r.approvals_count}/${r.approvals_required}) → ${label(r.invoice_status)}`)
      await reload()
    } catch (e) { setErr(`Invoice #${id}: ${(e as Error).message}`) } finally { setBusy(null) }
  }
  return (
    <div className="space-y-6">
      <PageHeader title="Approvals" subtitle="Only invoices without open blocking exceptions appear here. The uploader and anyone who corrected an invoice cannot approve it; invoices above the threshold need two different approvers. Approval only queues the invoice for the accounting export — it never pays." />
      <Section title="Approver">
        <div className="max-w-sm"><label className="label" htmlFor="ap-name">Approving as (demo identity)</label><input id="ap-name" data-testid="queue-approver" className="input" value={approver} onChange={(e) => setApprover(e.target.value)} /></div>
      </Section>
      <Success message={msg} /><ErrorBox message={err} />
      {loading && !data ? <Loading /> : error ? <ErrorBox message={error} /> : !data?.items.length ? (
        <Empty title="Nothing waiting for approval">Load the demo invoices or clear exceptions in the queue.</Empty>
      ) : (
        <Section title={`${data.items.length} invoice(s) waiting`}>
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200" data-testid="approval-table">
              <thead><tr><th className="th">#</th><th className="th">Vendor</th><th className="th">Invoice no.</th><th className="th">Due</th><th className="th text-right">Total</th><th className="th">Approvals</th><th className="th">Status</th><th className="th" /></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((i) => (
                  <tr key={i.id} data-testid="approval-row">
                    <td className="td"><Link className="font-medium text-teal-700 hover:underline" to={`/invoices/${i.id}`}>{i.id}</Link></td>
                    <td className="td">{i.vendor_name}</td><td className="td font-mono text-xs">{i.invoice_number}</td><td className="td text-xs">{i.due_date ?? '—'}</td>
                    <td className="td whitespace-nowrap text-right font-mono">{money(i.total, i.currency)}</td>
                    <td className="td">{i.approvals_count}/{i.approvals_required}{i.approvals_required > 1 && <span className="ml-1 text-xs text-violet-700">two approvers</span>}</td>
                    <td className="td"><StatusBadge status={i.status} /></td>
                    <td className="td"><button className="btn-primary px-3 py-1" disabled={busy !== null} onClick={() => approve(i.id)} data-testid={`approve-${i.id}`}>{busy === i.id && <Spinner />}Approve</button></td>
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
