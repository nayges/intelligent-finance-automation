export const pct = (v: number | null | undefined, digits = 1) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(digits)}%`)
export const num = (v: number | null | undefined, digits = 0) => (v === null || v === undefined ? '—' : v.toLocaleString('en-CA', { maximumFractionDigits: digits, minimumFractionDigits: digits }))
/** Money arrives as a decimal string; it is only formatted for display, never re-computed with floats. */
export const money = (v: string | null | undefined, currency?: string | null) => {
  if (v === null || v === undefined) return '—'
  const [i, f = '00'] = v.replace('-', '').split('.')
  const grouped = i.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${v.startsWith('-') ? '−' : ''}${grouped}.${f.padEnd(2, '0').slice(0, 2)}${currency ? ` ${currency}` : ''}`
}
export const totals = (m: Record<string, string> | undefined) => (!m || !Object.keys(m).length ? '—' : Object.entries(m).map(([c, v]) => money(v, c)).join(' · '))
export const dateTime = (v: string | null | undefined) => (v ? new Date(v).toLocaleString('en-CA', { dateStyle: 'medium', timeStyle: 'short' }) : '—')
export const day = (v: string | null | undefined) => v ?? '—'
export const label = (s: string) => s.replace(/_/g, ' ')
