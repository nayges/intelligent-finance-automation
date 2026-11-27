import { api } from '../api'
import { ErrorBox, Kpi, Loading, PageHeader, Section } from '../components/ui'
import { useLoad } from '../hooks'
import { label, pct } from '../format'

export default function Evaluation() {
  const { data: e, error, loading } = useLoad(api.evaluation)
  if (loading && !e) return <Loading />
  if (error) return <ErrorBox message={error} />
  if (!e) return null
  if (!e.available || e.evaluated === 0) return <><PageHeader title="Accuracy evaluation" /><p className="text-slate-600">Load the 50 synthetic demo invoices first (Invoice inbox → Load).</p></>
  return (
    <div className="space-y-6">
      <PageHeader title="Accuracy evaluation" subtitle={<>Synthetic, labelled data — n = {e.evaluated} documents, {e.fields_evaluated} fields on readable documents. {e.method}</>} />
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Kpi testId="eval-field-accuracy" label="Field accuracy" value={pct(e.field_accuracy_overall)} hint={`${e.field_errors.length} field errors`} />
        <Kpi testId="eval-match-precision" label="Match precision" value={pct(e.match.precision)} hint={`recall ${pct(e.match.recall)} · TP ${e.match.true_positive} FP ${e.match.false_positive} FN ${e.match.false_negative}`} />
        <Kpi label="Exception rate" value={pct(e.exception_rate.observed)} hint={`${pct(e.exception_rate.expected_by_design)} seeded by design`} />
        <Kpi label="Duplicates caught" value={`${e.duplicates.true_positive}/${e.duplicates.true_positive + e.duplicates.false_negative}`} hint={`${e.duplicates.false_positive} false alarms`} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Field accuracy by field">
          <table className="min-w-full text-sm" data-testid="field-accuracy"><tbody>
            {Object.entries(e.field_accuracy).map(([k, v]) => <tr key={k} className="border-b border-slate-100"><td className="py-1.5">{label(k)}</td><td className="py-1.5 text-right font-mono">{pct(v)}</td></tr>)}
          </tbody></table>
        </Section>
        <Section title="Seeded problems detected (recall)">
          <table className="min-w-full text-sm"><tbody>
            {Object.entries(e.expected_exception_recall).map(([k, v]) => <tr key={k} className="border-b border-slate-100"><td className="py-1.5 font-mono text-xs">{k}</td><td className="py-1.5 text-right font-mono">{pct(v)}</td></tr>)}
          </tbody></table>
          <p className="mt-3 text-xs text-slate-500">Unreadable pages: {e.unreadable.true_positive} caught, {e.unreadable.false_negative} missed, {e.unreadable.false_positive} false alarms.</p>
        </Section>
        <Section title="Field errors" subtitle="Every mismatch between what was printed and what was extracted">
          {e.field_errors.length === 0 ? <p className="text-sm text-slate-500">None.</p> : (
            <ul className="space-y-1 text-xs">{e.field_errors.map((f, i) => <li key={i}><span className="font-mono">{f.file}</span>: {label(f.field)} expected <strong>{String(f.expected)}</strong>, got <strong>{String(f.extracted)}</strong></li>)}</ul>
          )}
          <div className="mt-3 text-sm font-medium text-slate-700">Clean invoices that were flagged</div>
          {e.clean_invoices_flagged.length === 0 ? <p className="text-xs text-slate-500">None.</p> : <ul className="text-xs">{e.clean_invoices_flagged.map((c) => <li key={c.file}><span className="font-mono">{c.file}</span>: {c.raised.join(', ')}</li>)}</ul>}
        </Section>
        <Section title="Processing time (median per method)">
          <table className="min-w-full text-sm"><tbody>
            {Object.entries(e.processing_ms_median_by_method).map(([k, v]) => <tr key={k} className="border-b border-slate-100"><td className="py-1.5">{label(k)}</td><td className="py-1.5 text-right font-mono">{v} ms</td></tr>)}
          </tbody></table>
        </Section>
      </div>
      <Section title="Limitations" testId="limitations">
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">{e.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
      </Section>
    </div>
  )
}
