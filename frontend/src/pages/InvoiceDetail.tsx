import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, saveBlob } from '../api'
import { Confidence, ErrorBox, Field, Loading, PageHeader, Section, Spinner, StatusBadge, Success } from '../components/ui'
import { useLoad } from '../hooks'
import { dateTime, label, money } from '../format'
import type { InvException, InvoiceDetail as Inv, Vendor } from '../types'

function ExceptionRow({ e, onDone }: { e: InvException; onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const [actor, setActor] = useState('Omar Approver')
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <li className="rounded-lg border border-slate-200 p-3" data-testid={`exception-${e.code}`}>
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={e.severity} /><span className="font-mono text-xs text-slate-700">{e.code}</span><StatusBadge status={e.status} />
        {e.status === 'open' && e.overridable && <button className="btn-secondary ml-auto px-3 py-1" onClick={() => setOpen(!open)} data-testid="override-toggle">Override…</button>}
        {e.status === 'open' && !e.overridable && <span className="ml-auto text-xs text-slate-500">Not overridable: correct the fields or reject</span>}
      </div>
      <p className="mt-1 text-sm text-slate-700">{e.message}</p>
      {e.resolved_by && <p className="mt-1 text-xs text-slate-500">{label(e.status)} by {e.resolved_by} · {dateTime(e.resolved_at)}{e.resolution_note && ` — “${e.resolution_note}”`}</p>}
      {open && (
        <form className="mt-3 grid gap-2 sm:grid-cols-[12rem_1fr_auto]" onSubmit={async (ev) => {
          ev.preventDefault(); setBusy(true); setErr('')
          try { await api.resolve(e.id, { actor, note }); onDone() } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
        }}>
          <div><label className="label" htmlFor={`oa-${e.id}`}>Your name</label><input id={`oa-${e.id}`} className="input" value={actor} onChange={(x) => setActor(x.target.value)} /></div>
          <div><label className="label" htmlFor={`on-${e.id}`}>Justification (audited)</label><input id={`on-${e.id}`} data-testid="override-note" className="input" value={note} onChange={(x) => setNote(x.target.value)} placeholder="e.g. price increase agreed with buyer, e-mail 2 Oct" /></div>
          <div className="flex items-end"><button className="btn-primary" disabled={busy} data-testid="override-submit">{busy && <Spinner />}Record override</button></div>
          {err && <div className="sm:col-span-3"><ErrorBox message={err} /></div>}
        </form>
      )}
    </li>
  )
}

function CorrectionForm({ inv, vendors, onDone }: { inv: Inv; vendors: Vendor[]; onDone: () => void }) {
  const [f, setF] = useState({
    actor: 'Pat Corrector', vendor_id: inv.vendor_id ? String(inv.vendor_id) : '', invoice_number: inv.invoice_number ?? '', invoice_date: inv.invoice_date ?? '',
    due_date: inv.due_date ?? '', po_number: inv.po_number ?? '', currency: inv.currency ?? '', subtotal: inv.subtotal ?? '', tax_amount: inv.tax_amount ?? '', total: inv.total ?? '',
  })
  const [lines, setLines] = useState(inv.lines.map((l) => ({ description: l.description, quantity: l.quantity, unit_price: l.unit_price, amount: l.amount })))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const input = (k: keyof typeof f, lbl: string, type = 'text') => (
    <div><label className="label" htmlFor={`c-${k}`}>{lbl}</label><input id={`c-${k}`} data-testid={`correct-${k}`} type={type} className="input" value={f[k]} onChange={set(k)} /></div>
  )
  return (
    <form className="space-y-4" data-testid="correction-form" onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setErr('')
      const body: Record<string, unknown> = { actor: f.actor }
      const opt = (v: string) => (v === '' ? null : v)
      body.vendor_id = f.vendor_id ? Number(f.vendor_id) : null
      for (const k of ['invoice_number', 'invoice_date', 'due_date', 'po_number', 'currency', 'subtotal', 'tax_amount', 'total'] as const) body[k] = opt(f[k])
      body.lines = lines.filter((l) => l.description.trim())
      try { await api.correct(inv.id, body); onDone() } catch (x) { setErr((x as Error).message) } finally { setBusy(false) }
    }}>
      <p className="text-sm text-slate-600">Corrections are audited, re-run validation and PO matching, and invalidate earlier approvals. The person who corrects an invoice cannot approve it.</p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {input('actor', 'Your name')}
        <div><label className="label" htmlFor="c-vendor">Vendor</label><select id="c-vendor" data-testid="correct-vendor" className="input" value={f.vendor_id} onChange={set('vendor_id')}><option value="">— unknown —</option>{vendors.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></div>
        {input('invoice_number', 'Invoice number')}{input('invoice_date', 'Invoice date', 'date')}{input('due_date', 'Due date', 'date')}{input('po_number', 'PO number')}
        {input('currency', 'Currency (ISO)')}{input('subtotal', 'Subtotal')}{input('tax_amount', 'Tax')}{input('total', 'Total')}
      </div>
      <div className="space-y-2">
        <div className="text-sm font-medium text-slate-700">Line items</div>
        {lines.map((l, i) => (
          <div key={i} className="grid grid-cols-2 gap-2 sm:grid-cols-[1fr_6rem_8rem_8rem_auto]">
            {(['description', 'quantity', 'unit_price', 'amount'] as const).map((k) => (
              <input key={k} aria-label={`Line ${i + 1} ${label(k)}`} className="input" value={l[k]} placeholder={label(k)} onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)))} />
            ))}
            <button type="button" className="btn-secondary px-2" aria-label={`Remove line ${i + 1}`} onClick={() => setLines(lines.filter((_, j) => j !== i))}>✕</button>
          </div>
        ))}
        <button type="button" className="btn-secondary px-3 py-1" onClick={() => setLines([...lines, { description: '', quantity: '1', unit_price: '0.00', amount: '0.00' }])}>Add line</button>
      </div>
      <ErrorBox message={err} />
      <button className="btn-primary" disabled={busy} data-testid="correct-submit">{busy && <Spinner />}Save corrections and re-validate</button>
    </form>
  )
}

function DecisionPanel({ inv, onDone }: { inv: Inv; onDone: (m: string) => void }) {
  const [approver, setApprover] = useState('Omar Approver')
  const [comment, setComment] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState('')
  const canApprove = ['ready_for_approval', 'partially_approved'].includes(inv.status)
  const locked = ['approved', 'exported', 'rejected'].includes(inv.status)
  const go = async (decision: 'approved' | 'rejected') => {
    setBusy(decision); setErr('')
    try {
      const r = await api.decide({ invoice_id: inv.id, decision, approver, comment: comment || undefined })
      onDone(r.created ? `${decision === 'approved' ? 'Approval' : 'Rejection'} recorded (${r.approvals_count}/${r.approvals_required} approvals). Status: ${label(r.invoice_status)}.` : 'This decision was already recorded.')
    } catch (x) { setErr((x as Error).message) } finally { setBusy('') }
  }
  return (
    <Section title="Approval" testId="decision-panel" subtitle={`${inv.approvals_count} of ${inv.approvals_required} approval(s)${inv.approvals_required > 1 ? ' — above the two-approver threshold' : ''}`}>
      {inv.approvals.length > 0 && (
        <ul className="mb-4 space-y-1 text-sm">{inv.approvals.map((a) => <li key={a.id}><StatusBadge status={a.decision} /> <strong>{a.approver}</strong> (level {a.level}) · {dateTime(a.created_at)}{a.comment && ` — “${a.comment}”`}</li>)}</ul>
      )}
      {locked ? <p className="text-sm text-slate-600">This invoice is {label(inv.status)}; no further decisions.</p> : (
        <div className="space-y-3">
          {!canApprove && <p className="text-sm text-amber-800">Approval is blocked until every blocking exception is corrected or overridden. Rejection is always possible.</p>}
          <div className="grid gap-3 sm:grid-cols-2">
            <div><label className="label" htmlFor="approver">Approver (demo identity)</label><input id="approver" data-testid="approver-name" className="input" value={approver} onChange={(e) => setApprover(e.target.value)} /></div>
            <div><label className="label" htmlFor="comment">Comment (required to reject)</label><input id="comment" data-testid="approval-comment" className="input" value={comment} onChange={(e) => setComment(e.target.value)} /></div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" disabled={!canApprove || !!busy} data-testid="approve-button" onClick={() => go('approved')}>{busy === 'approved' && <Spinner />}Approve for export</button>
            <button className="btn-danger" disabled={!!busy} data-testid="reject-button" onClick={() => go('rejected')}>{busy === 'rejected' && <Spinner />}Reject</button>
          </div>
          <ErrorBox message={err} />
        </div>
      )}
    </Section>
  )
}

export default function InvoiceDetail() {
  const { id = '' } = useParams()
  const { data: inv, error, loading, reload } = useLoad(() => api.invoice(id), [id])
  const { data: vendors } = useLoad(api.vendors)
  const { data: audit, reload: reloadAudit } = useLoad(() => api.audit({ invoice_id: id }), [id])
  const [editing, setEditing] = useState(false)
  const [showText, setShowText] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  const refresh = (m = '') => { setMsg(m); setEditing(false); reload(); reloadAudit() }
  if (loading && !inv) return <Loading />
  if (error) return <ErrorBox message={error} />
  if (!inv) return null
  const fc = inv.field_confidence
  const locked = ['approved', 'exported', 'rejected'].includes(inv.status)
  return (
    <div className="space-y-6">
      <PageHeader title={`Invoice #${inv.id} · ${inv.vendor_name ?? inv.vendor_name_raw ?? 'unknown vendor'}`}
        subtitle={<span className="flex flex-wrap items-center gap-2"><StatusBadge status={inv.status} /> {inv.source_filename} · {label(inv.extraction_method)}{inv.ocr_confidence !== null && ` (OCR ${Math.round(inv.ocr_confidence)}%)`} · processed in {inv.processing_ms ?? '—'} ms · uploaded by {inv.uploaded_by}</span>}
        actions={<>
          <Link to="/invoices" className="btn-secondary">Back to inbox</Link>
          <button className="btn-secondary" onClick={async () => { try { saveBlob(await api.document(inv.id), inv.source_filename) } catch (e) { setErr((e as Error).message) } }}>Download original</button>
          <button className="btn-secondary" onClick={() => api.match(inv.id, { actor: 'Dana Clerk' }).then(() => refresh('PO matching re-run.')).catch((e) => setErr(e.message))} disabled={locked} data-testid="rematch">Re-run match</button>
        </>} />
      <Success message={msg} /><ErrorBox message={err} />
      {inv.duplicate_of_id && <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">Possible double payment: this looks like a duplicate of <Link className="underline" to={`/invoices/${inv.duplicate_of_id}`}>invoice #{inv.duplicate_of_id}</Link>. Reject it unless the vendor confirms otherwise.</div>}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Section title="Extracted fields" subtitle="Confidence comes from OCR word confidence (or 99% for embedded text); 100% marks a human correction" actions={!locked && <button className="btn-secondary" onClick={() => setEditing(!editing)} data-testid="edit-toggle">{editing ? 'Cancel' : 'Correct fields'}</button>}>
            {editing && vendors ? <CorrectionForm inv={inv} vendors={vendors} onDone={() => refresh('Corrections saved; invoice re-validated.')} /> : (
              <dl className="grid grid-cols-2 gap-4 md:grid-cols-3" data-testid="fields">
                <Field label="Vendor">{inv.vendor_name ?? <span className="text-rose-700">Not in vendor master ({inv.vendor_name_raw ?? '—'})</span>}<Confidence value={fc.vendor} /></Field>
                <Field label="Invoice number">{inv.invoice_number ?? '—'}<Confidence value={fc.invoice_number} /></Field>
                <Field label="PO number">{inv.po_number ?? '—'}<Confidence value={fc.po_number} /></Field>
                <Field label="Invoice date">{inv.invoice_date ?? '—'}<Confidence value={fc.invoice_date} /></Field>
                <Field label="Due date">{inv.due_date ?? '—'}<Confidence value={fc.due_date} /></Field>
                <Field label="Currency">{inv.currency ?? '—'}<Confidence value={fc.currency} /></Field>
                <Field label="Subtotal">{money(inv.subtotal)}<Confidence value={fc.subtotal} /></Field>
                <Field label={`Tax${inv.tax_label ? ` (${inv.tax_label})` : ''}`}>{money(inv.tax_amount)}<Confidence value={fc.tax_amount} /></Field>
                <Field label="Total"><strong>{money(inv.total, inv.currency)}</strong><Confidence value={fc.total} /></Field>
              </dl>
            )}
          </Section>
          <Section title="Line items and PO match" subtitle={inv.match ? `${label(inv.match.status)}${inv.match.details.po_number ? ` against ${inv.match.details.po_number}` : ''}${inv.match.details.reason ? ` — ${inv.match.details.reason}` : ''} · tolerance ${inv.match.details.tolerance ?? '—'}` : undefined}>
            {inv.lines.length === 0 ? <p className="text-sm text-slate-500">No line items extracted.</p> : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200" data-testid="lines-table">
                  <thead><tr><th className="th">#</th><th className="th">Description</th><th className="th text-right">Qty</th><th className="th text-right">Unit price</th><th className="th text-right">Amount</th><th className="th">PO price</th><th className="th">Remaining qty</th><th className="th">Check</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {inv.lines.map((l) => {
                      const m = inv.match?.details.lines?.find((x) => x.line_no === l.line_no)
                      return (
                        <tr key={l.id}>
                          <td className="td">{l.line_no}</td><td className="td">{l.description}</td>
                          <td className="td text-right font-mono">{Number(l.quantity)}</td><td className="td text-right font-mono">{money(l.unit_price)}</td><td className="td text-right font-mono">{money(l.amount)}</td>
                          <td className="td font-mono text-xs">{m?.po_price ? `${money(m.po_price)} (${m.price_variance_pct}%)` : '—'}</td>
                          <td className="td font-mono text-xs">{m?.remaining_qty ? Number(m.remaining_qty) : '—'}</td>
                          <td className="td">{m ? <StatusBadge status={m.status === 'ok' ? 'matched' : 'mismatch'} /> : '—'}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Section>
          <Section title="Document text" subtitle="Untrusted content: shown as plain text, never interpreted" actions={<button className="btn-secondary" onClick={() => setShowText(!showText)}>{showText ? 'Hide' : 'Show'} text</button>}>
            {showText ? <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 font-mono text-xs text-slate-700" data-testid="raw-text">{inv.raw_text || '(no text extracted)'}</pre> : <p className="text-sm text-slate-500">{inv.raw_text.length} characters extracted · SHA-256 {inv.file_sha256.slice(0, 16)}…</p>}
          </Section>
        </div>
        <div className="space-y-6">
          <Section title="Exceptions" testId="exceptions-panel" subtitle={`${inv.exceptions.filter((e) => e.status === 'open').length} open`}>
            {inv.exceptions.length === 0 ? <p className="text-sm text-emerald-700">No exceptions: all checks passed.</p> : (
              <ul className="space-y-2">{inv.exceptions.map((e) => <ExceptionRow key={e.id} e={e} onDone={() => refresh('Override recorded.')} />)}</ul>
            )}
          </Section>
          <DecisionPanel inv={inv} onDone={refresh} />
          <Section title="Audit trail" subtitle="Append-only (enforced by a database trigger)">
            <ol className="max-h-96 space-y-2 overflow-auto text-xs" data-testid="invoice-audit">
              {(audit ?? []).map((a) => <li key={a.id} className="border-l-2 border-teal-200 pl-2"><div className="font-medium text-slate-800">{a.action}</div><div className="text-slate-500">{a.actor} · {dateTime(a.at)}</div></li>)}
            </ol>
          </Section>
        </div>
      </div>
    </div>
  )
}
