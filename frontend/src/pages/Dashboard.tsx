import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { Empty, ErrorBox, Kpi, Loading, PageHeader, Section } from '../components/ui'
import { useLoad } from '../hooks'
import { label, num, pct, totals } from '../format'

const STATUS_ORDER = ['needs_review', 'ready_for_approval', 'partially_approved', 'approved', 'exported', 'rejected']
const STATUS_COLOR: Record<string, string> = { needs_review: '#f59e0b', ready_for_approval: '#0ea5e9', partially_approved: '#8b5cf6', approved: '#10b981', exported: '#14b8a6', rejected: '#f43f5e' }
const METHOD_COLOR = ['#0f766e', '#6366f1', '#f59e0b', '#94a3b8', '#f43f5e']

export default function Dashboard() {
  const { data: m, error, loading } = useLoad(api.metrics)
  if (loading && !m) return <Loading />
  if (error) return <ErrorBox message={error} />
  if (!m) return null
  if (m.invoices === 0) {
    return (
      <>
        <PageHeader title="AP dashboard" />
        <Empty title="No invoices yet" action={<Link to="/invoices" className="btn-primary">Go to the invoice inbox</Link>}>
          Upload a PDF, image or e-mail text invoice, or load the 50 synthetic demo invoices.
        </Empty>
      </>
    )
  }
  const statusData = STATUS_ORDER.map((s) => ({ status: label(s), count: m.by_status[s] ?? 0, fill: STATUS_COLOR[s] }))
  const excData = Object.entries(m.open_exceptions_by_code).map(([code, count]) => ({ code: label(code), count }))
  const methodData = Object.entries(m.by_extraction_method).map(([name, value], i) => ({ name: label(name), value, fill: METHOD_COLOR[i % METHOD_COLOR.length] }))
  return (
    <div className="space-y-6">
      <PageHeader title="AP dashboard" subtitle="Every figure is computed from stored invoice, exception, approval and audit records. Amounts are summed per currency with exact decimal arithmetic (no FX conversion)." />
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Kpi testId="kpi-invoices" label="Invoices received" value={num(m.invoices)} hint={`${m.by_status.needs_review ?? 0} need review`} />
        <Kpi testId="kpi-exception-rate" label="Exception rate" value={pct(m.exception_rate)} hint={`${m.invoices_with_blocking_exceptions} with a blocking exception`} />
        <Kpi testId="kpi-touchless" label="Touchless rate" value={pct(m.touchless_rate)} hint="No blocking exception, no correction" />
        <Kpi testId="kpi-processing" label="Processing time (median)" value={m.processing_ms.median === null ? '—' : `${num(m.processing_ms.median, 1)} ms`} hint={`p95 ${num(m.processing_ms.p95, 0)} ms · OCR pages are slower`} />
        <Kpi testId="kpi-awaiting" label="Awaiting approval" value={<span className="text-base">{totals(m.amounts.awaiting_approval)}</span>} hint={`${(m.by_status.ready_for_approval ?? 0) + (m.by_status.partially_approved ?? 0)} invoices`} />
        <Kpi testId="kpi-duplicates" label="Duplicates flagged" value={num(m.duplicates_flagged)} hint={<span>{totals(m.amounts.duplicates_flagged)}</span>} />
        <Kpi testId="kpi-capacity" label="Labour capacity (estimate)" value={`${num(m.labor_capacity.hours, 1)} h`} hint="Capacity, not cash savings" />
        <Kpi testId="kpi-payments" label="Payments made" value="0" hint="By design: export only, never pays" />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Invoices by status">
          <div className="h-64" role="img" aria-label="Bar chart of invoices by status">
            <ResponsiveContainer><BarChart data={statusData}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="status" fontSize={11} interval={0} angle={-25} textAnchor="end" height={60} /><YAxis allowDecimals={false} fontSize={12} /><Tooltip /><Bar dataKey="count" isAnimationActive={false}>{statusData.map((d) => <Cell key={d.status} fill={d.fill} />)}</Bar></BarChart></ResponsiveContainer>
          </div>
        </Section>
        <Section title="Open exceptions by type" subtitle={`${m.open_exceptions} open (blocking and warnings)`}>
          {excData.length === 0 ? <p className="py-16 text-center text-sm text-slate-500">No open exceptions.</p> : (
            <div className="h-64" role="img" aria-label="Bar chart of open exceptions by code">
              <ResponsiveContainer><BarChart data={excData} layout="vertical" margin={{ left: 40 }}><CartesianGrid strokeDasharray="3 3" /><XAxis type="number" allowDecimals={false} fontSize={12} /><YAxis type="category" dataKey="code" width={140} fontSize={11} /><Tooltip /><Bar dataKey="count" fill="#f59e0b" isAnimationActive={false} /></BarChart></ResponsiveContainer>
            </div>
          )}
        </Section>
        <Section title="Extraction method" subtitle="Embedded PDF text, OCR of scans/images, or plain-text e-mail">
          <div className="h-64" role="img" aria-label="Pie chart of extraction methods">
            <ResponsiveContainer><PieChart><Pie data={methodData} dataKey="value" nameKey="name" outerRadius={85} label isAnimationActive={false}>{methodData.map((d) => <Cell key={d.name} fill={d.fill} />)}</Pie><Legend /><Tooltip /></PieChart></ResponsiveContainer>
          </div>
        </Section>
        <Section title="Amounts by stage" subtitle="Per currency; never converted or added across currencies">
          <dl className="space-y-2 text-sm">
            {(['in_review', 'awaiting_approval', 'approved_not_exported', 'exported'] as const).map((k) => (
              <div key={k} className="flex flex-wrap justify-between gap-2 border-b border-slate-100 pb-2"><dt className="text-slate-500">{label(k)}</dt><dd className="font-medium text-slate-900">{totals(m.amounts[k])}</dd></div>
            ))}
          </dl>
        </Section>
      </div>
      <Section title="How these numbers are calculated" testId="methodology">
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">
          <li><strong>Exception rate</strong> = invoices that ever had a blocking exception ÷ invoices received.</li>
          <li><strong>Touchless rate</strong> = invoices with no blocking exception and no human correction ÷ invoices received.</li>
          <li><strong>Processing time</strong> = server-side time from upload to validated record (text extraction/OCR, parsing, validation, matching), measured per invoice.</li>
          <li><strong>Labour capacity</strong> = {m.labor_capacity.formula}, with {m.labor_capacity.assumptions.manual_minutes_per_invoice} min manual keying, {m.labor_capacity.assumptions.review_minutes_per_exception} min per exception (configurable assumptions). {m.labor_capacity.note}</li>
        </ul>
      </Section>
    </div>
  )
}
