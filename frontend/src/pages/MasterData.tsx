import { api } from '../api'
import { ErrorBox, Loading, PageHeader, Section } from '../components/ui'
import { useLoad } from '../hooks'
import { money } from '../format'

export default function MasterData() {
  const { data: vendors, error, loading } = useLoad(api.vendors)
  const { data: pos } = useLoad(api.purchaseOrders)
  if (loading && !vendors) return <Loading />
  if (error) return <ErrorBox message={error} />
  const vname = Object.fromEntries((vendors ?? []).map((v) => [v.id, v.name]))
  return (
    <div className="space-y-6">
      <PageHeader title="Vendors & purchase orders" subtitle="Fictional master data used for vendor resolution, tax rules, GL coding and PO matching." />
      <Section title={`Vendors (${vendors?.length ?? 0})`}>
        {!vendors?.length ? <p className="text-sm text-slate-500">No vendors loaded. Load the demo data from the invoice inbox.</p> : (
          <div className="overflow-x-auto"><table className="min-w-full divide-y divide-slate-200" data-testid="vendor-table">
            <thead><tr><th className="th">Code</th><th className="th">Name</th><th className="th">Tax ID</th><th className="th">Jurisdiction</th><th className="th">Currency</th><th className="th">GL account</th></tr></thead>
            <tbody className="divide-y divide-slate-100">{vendors.map((v) => <tr key={v.id}><td className="td font-mono text-xs">{v.code}</td><td className="td">{v.name}</td><td className="td font-mono text-xs">{v.tax_id}</td><td className="td">{v.country}-{v.region}</td><td className="td">{v.currency}</td><td className="td">{v.gl_account}</td></tr>)}</tbody>
          </table></div>
        )}
      </Section>
      <Section title={`Purchase orders (${pos?.length ?? 0})`}>
        <div className="overflow-x-auto"><table className="min-w-full divide-y divide-slate-200">
          <thead><tr><th className="th">PO</th><th className="th">Vendor</th><th className="th">Lines</th></tr></thead>
          <tbody className="divide-y divide-slate-100">{(pos ?? []).map((p) => (
            <tr key={p.id}><td className="td font-mono text-xs">{p.po_number}</td><td className="td">{vname[p.vendor_id]}</td>
              <td className="td text-xs">{p.lines.map((l) => <div key={l.id}>{Number(l.quantity)} × {l.description} @ {money(l.unit_price)} {p.currency}</div>)}</td></tr>
          ))}</tbody>
        </table></div>
      </Section>
    </div>
  )
}
