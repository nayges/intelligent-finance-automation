import { PageHeader, Section } from '../components/ui'
import type { Meta } from '../types'

export default function Settings({ meta }: { meta: Meta | null }) {
  if (!meta) return null
  return (
    <div className="space-y-6">
      <PageHeader title="Policy & settings" subtitle="Read-only view of the server configuration. Change it through environment variables (see .env.example)." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Policy">
          <dl className="space-y-2 text-sm">
            <div><dt className="text-slate-500">Accepted currencies</dt><dd>{meta.policy.currencies.join(', ')}</dd></div>
            <div><dt className="text-slate-500">PO price tolerance</dt><dd>{meta.policy.price_tolerance}</dd></div>
            <div><dt className="text-slate-500">Two approvers above</dt><dd>{meta.policy.second_approval_threshold} (in the invoice currency; no FX conversion)</dd></div>
            <div><dt className="text-slate-500">Duplicate window</dt><dd>{meta.policy.duplicate_window_days} days</dd></div>
            <div><dt className="text-slate-500">Payments</dt><dd>{meta.payments}</dd></div>
          </dl>
        </Section>
        <Section title="Runtime">
          <dl className="space-y-2 text-sm">
            <div><dt className="text-slate-500">Mode</dt><dd>{meta.mode}</dd></div>
            <div><dt className="text-slate-500">Tesseract OCR</dt><dd>{meta.ocr.tesseract ? 'available' : 'not installed — scans will be marked unreadable'}</dd></div>
            <div><dt className="text-slate-500">pdftoppm (poppler)</dt><dd>{meta.ocr.pdftoppm ? 'available' : 'not installed'}</dd></div>
            <div><dt className="text-slate-500">Low-confidence warning below</dt><dd>{meta.ocr.min_confidence}%</dd></div>
          </dl>
        </Section>
      </div>
      <Section title="Exception catalogue">
        <div className="overflow-x-auto"><table className="min-w-full divide-y divide-slate-200" data-testid="catalogue">
          <thead><tr><th className="th">Code</th><th className="th">Severity</th><th className="th">Overridable</th><th className="th">Meaning</th></tr></thead>
          <tbody className="divide-y divide-slate-100">{Object.entries(meta.exception_catalogue).map(([k, v]) => <tr key={k}><td className="td font-mono text-xs">{k}</td><td className="td">{v.severity}</td><td className="td">{v.overridable ? 'yes, with reason' : 'no'}</td><td className="td">{v.title}</td></tr>)}</tbody>
        </table></div>
      </Section>
    </div>
  )
}
