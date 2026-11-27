import { expect, test, type Page } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const FIX = path.resolve(path.dirname(fileURLToPath(import.meta.url)), 'fixtures')

test.beforeEach(async ({ request }) => {
  expect((await request.post('/api/demo/reset')).ok()).toBeTruthy()
})

async function masterOnly(page: Page) {
  expect((await page.request.post('/api/demo/load', { data: { include_invoices: false } })).ok()).toBeTruthy()
}

async function uploadFixture(page: Page, file: string, who = 'Dana Clerk') {
  await page.goto('/invoices')
  await page.getByTestId('file-input').setInputFiles(path.join(FIX, file))
  await page.getByLabel('Uploaded by (demo identity)').fill(who)
  await page.getByTestId('upload-button').click()
  await expect(page).toHaveURL(/\/invoices\/\d+$/)
}

test('empty state and demo labelling', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByTestId('demo-banner')).toContainText('synthetic invoices')
  await expect(page.getByTestId('demo-banner')).toContainText('Nothing is ever paid')
  await expect(page.getByTestId('empty-state')).toContainText('No invoices yet')
})

test('upload → validated → separation of duties → approve → export (not paid)', async ({ page }) => {
  await masterOnly(page)
  await uploadFixture(page, 'kfc-clean-invoice.txt')
  await expect(page.getByText('ready for approval').first()).toBeVisible()
  await expect(page.getByTestId('exceptions-panel')).toContainText('No exceptions')
  await expect(page.getByTestId('fields')).toContainText('KFC-E2E-0001')
  await expect(page.getByTestId('lines-table')).toContainText('Office cleaning')
  // the uploader cannot approve their own invoice
  await page.getByTestId('approver-name').fill('Dana Clerk')
  await page.getByTestId('approve-button').click()
  await expect(page.getByTestId('decision-panel').getByTestId('error')).toContainText('Separation of duties')
  await page.getByTestId('approver-name').fill('Omar Approver')
  await page.getByTestId('approve-button').click()
  await expect(page.getByTestId('success')).toContainText('Approval recorded (1/1 approvals)')
  await page.getByTestId('nav-exports').click()
  await expect(page.getByText('1 approved invoice(s) not yet exported')).toBeVisible()
  await page.getByTestId('create-export').click()
  await expect(page.getByTestId('success')).toContainText('1 invoices, 3 journal rows')
  await page.getByTestId('preview-1').click()
  await expect(page.getByTestId('csv-preview')).toContainText('not_paid')
  await expect(page.getByTestId('csv-preview')).toContainText('1522.50')
})

test('large invoice needs two different approvers', async ({ page }) => {
  await masterOnly(page)
  await uploadFixture(page, 'bll-large-invoice.txt')
  await expect(page.getByTestId('decision-panel')).toContainText('two-approver threshold')
  await page.getByTestId('nav-approvals').click()
  const row = page.getByTestId('approval-row').first()
  await expect(row).toContainText('7,021.88 CAD')
  await row.getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByTestId('success')).toContainText('(1/2) → partially approved')
  await page.getByTestId('approval-row').first().getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByTestId('success')).toContainText('already approved by you')
  await page.getByTestId('queue-approver').fill('Lee Controller')
  await page.getByTestId('approval-row').first().getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByTestId('success')).toContainText('(2/2) → approved')
  await expect(page.getByTestId('empty-state')).toBeVisible()
})

test('synthetic corpus: exceptions, override with reason, correction, evaluation', async ({ page }) => {
  test.setTimeout(120_000)
  await page.goto('/invoices')
  await page.getByTestId('load-demo').click()
  await expect(page.getByTestId('success')).toContainText('Ingested 50 synthetic invoices', { timeout: 90_000 })
  await expect(page.getByTestId('invoice-row')).toHaveCount(50)

  await page.getByTestId('nav-exceptions').click()
  await expect(page.getByTestId('exception-table')).toContainText('duplicate_file')
  await expect(page.getByTestId('exception-table')).toContainText('unreadable')
  // open a price-variance invoice and override with a justification
  await page.getByLabel('Type').selectOption('po_price_variance')
  await page.getByTestId('exception-row').first().getByRole('link').click()
  await page.getByTestId('exception-po_price_variance').getByTestId('override-toggle').click()
  await page.getByTestId('override-note').fill('Price increase agreed with the buyer by e-mail on 2 Oct')
  await page.getByTestId('override-submit').click()
  await expect(page.getByTestId('success')).toContainText('Override recorded')
  await expect(page.getByTestId('exception-po_price_variance')).toContainText('overridden')

  // correct the invoice whose number was missing
  await page.goto('/invoices?')
  await page.getByPlaceholder('Vendor, number, PO, file…').fill('nonum')
  await page.getByRole('button', { name: 'Search' }).click()
  await expect(page.getByTestId('invoice-row')).toHaveCount(1)
  await page.getByTestId('invoice-row').getByRole('link').click()
  await expect(page.getByTestId('exception-missing_invoice_number')).toBeVisible()
  await page.getByTestId('edit-toggle').click()
  await page.getByTestId('correct-invoice_number').fill('MPD-MANUAL-1')
  await page.getByTestId('correct-submit').click()
  await expect(page.getByTestId('success')).toContainText('re-validated')
  await expect(page.getByTestId('exception-missing_invoice_number')).toContainText('resolved')

  await page.getByTestId('nav-evaluation').click()
  await expect(page.getByTestId('eval-field-accuracy')).toContainText('%')
  await expect(page.getByTestId('limitations')).toContainText('synthetic')
  await page.getByTestId('nav-dashboard').click()
  await expect(page.getByTestId('kpi-invoices')).toContainText('50')
  await expect(page.getByTestId('kpi-payments')).toContainText('0')
})

test('mobile navigation works', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByTestId('menu-button').click()
  await page.getByRole('dialog').getByTestId('nav-settings').click()
  await expect(page.getByTestId('catalogue')).toContainText('duplicate_file')
})
