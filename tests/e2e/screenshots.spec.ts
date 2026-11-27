// Captures README screenshots from the running app: CAPTURE_SCREENSHOTS=1 npx playwright test screenshots.spec.ts
import { expect, test } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const OUT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../screenshots')
test.skip(!process.env.CAPTURE_SCREENSHOTS, 'set CAPTURE_SCREENSHOTS=1 to capture screenshots')

test('capture screenshots of a seeded demo', async ({ page, request }) => {
  test.setTimeout(180_000)
  await request.post('/api/demo/reset')
  expect((await request.post('/api/demo/load', { data: { actor: 'Dana Clerk' }, timeout: 120_000 })).ok()).toBeTruthy()
  const all = (await (await request.get('/api/invoices?limit=500')).json()).items
  const ready = all.filter((i: { status: string }) => i.status === 'ready_for_approval')
  const small = ready.filter((i: { total: string }) => Number(i.total) <= 5000)
  for (const i of small.slice(0, 6)) await request.post('/api/approvals', { data: { invoice_id: i.id, decision: 'approved', approver: 'Omar Approver' } })
  await request.post('/api/exports', { data: { actor: 'Lee Controller', idempotency_key: 'demo-batch-1' } })
  for (const i of small.slice(6, 9)) await request.post('/api/approvals', { data: { invoice_id: i.id, decision: 'approved', approver: 'Omar Approver' } })
  const big = ready.find((i: { total: string }) => Number(i.total) > 5000)
  if (big) await request.post('/api/approvals', { data: { invoice_id: big.id, decision: 'approved', approver: 'Omar Approver' } })
  const exc = await (await request.get('/api/exceptions?code=po_price_variance')).json()
  await request.post(`/api/exceptions/${exc[0].id}/resolve`, { data: { actor: 'Omar Approver', note: 'Price increase agreed with the buyer by e-mail on 2 Oct' } })
  const dup = all.find((i: { source_filename: string }) => i.source_filename.includes('resent'))
  await request.post('/api/approvals', { data: { invoice_id: dup.id, decision: 'rejected', approver: 'Omar Approver', comment: 'Duplicate of an invoice already received' } })
  const priceInv = exc[1]?.invoice_id ?? exc[0].invoice_id
  const scanned = all.find((i: { extraction_method: string; status: string }) => i.extraction_method === 'image_ocr' && i.status === 'ready_for_approval')
  const unreadable = all.find((i: { source_filename: string }) => i.source_filename.includes('unreadable'))

  const shot = async (url: string, name: string, ready: string, fn?: () => Promise<void>) => {
    await page.goto(url)
    await expect(page.getByText(ready).first()).toBeVisible()
    if (fn) await fn()
    await page.waitForTimeout(700)
    await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: true })
  }
  await shot('/', '01-ap-dashboard', 'Invoices by status')
  await shot('/invoices', '02-invoice-inbox', 'Upload an invoice')
  await shot(`/invoices/${scanned.id}`, '03-scanned-invoice-ocr', 'Extracted fields', async () => { await page.getByRole('button', { name: 'Show text' }).click() })
  await shot(`/invoices/${priceInv}`, '04-po-price-variance', 'Line items and PO match')
  await shot('/exceptions', '05-exception-queue', 'exception(s)')
  await shot(`/invoices/${unreadable.id}`, '06-unreadable-scan', 'unreadable')
  await shot('/approvals', '07-approval-queue', 'invoice(s) waiting')
  await shot('/exports', '08-journal-export', 'Export batches', async () => { await page.getByTestId('preview-1').click() })
  await shot('/evaluation', '09-accuracy-evaluation', 'Field accuracy by field')
  await shot('/audit', '10-audit-trail', 'Append-only')
  await page.setViewportSize({ width: 390, height: 844 })
  await shot('/', '11-mobile-dashboard', 'Invoices received')
})
