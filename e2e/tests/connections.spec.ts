import { expect, test } from '@playwright/test'

test.use({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true })

let wroteKeys = false

test.afterEach(async ({ page }) => {
  if (!wroteKeys) return
  wroteKeys = false
  for (const key of ['payments.payme_merchant_id', 'payments.payme_secret_key']) {
    const response = await page.request.delete(`/api/admin/settings/${encodeURIComponent(key)}`)
    expect(response.status()).toBe(200)
  }
})

test('the owner saves, reloads and disconnects shop keys on a 360 px phone without the secret coming back', async ({ page }) => {
  const username = process.env.OWNER_USERNAME ?? ''
  const password = process.env.OWNER_PASSWORD ?? ''
  if (!username || !password) throw new Error('OWNER_USERNAME and OWNER_PASSWORD must be set in .env for the e2e smoke')
  const secret = 'e2e-payme-secret-WXYZ'
  await page.goto('/login')
  await page.getByTestId('username').fill(username)
  await page.getByTestId('password').fill(password)
  await page.getByTestId('submit').click()
  await expect(page).toHaveURL(/\/admin/)
  await page.goto('/admin/connections')

  const cards = page.getByTestId('connection-card')
  await expect(cards).toHaveCount(4)
  await page.screenshot({ path: 'test-results/connections-initial.png', fullPage: true })
  const widths = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, inner: window.innerWidth }))
  expect(widths.scroll).toBeLessThanOrEqual(widths.inner)

  const payme = page.locator('[data-card="payme"]')
  const merchantInput = payme.locator('[data-key="payments.payme_merchant_id"]').getByTestId('connection-input')
  const secretInput = payme.locator('[data-key="payments.payme_secret_key"]').getByTestId('connection-input')
  if (await payme.getByTestId('connection-disconnect').isVisible()) throw new Error('This shop already has its own Payme keys; the test would erase them')
  await expect(payme.getByTestId('connection-save')).toBeDisabled()
  wroteKeys = true
  await merchantInput.fill('e2e-merchant')
  await secretInput.fill(secret)
  await payme.getByTestId('connection-save').click()
  await expect(payme.getByTestId('connection-saved')).toBeVisible()

  const settingsResponse = page.waitForResponse((response) => response.url().includes('/api/admin/settings') && response.request().method() === 'GET')
  await page.reload()
  expect(await (await settingsResponse).text()).not.toContain(secret)
  await expect(merchantInput).toHaveValue('e2e-merchant')
  await expect(secretInput).toHaveValue('')
  await expect(secretInput).toHaveAttribute('placeholder', /WXYZ/)
  await page.screenshot({ path: 'test-results/connections-saved.png', fullPage: true })

  await payme.getByTestId('connection-disconnect').click()
  await payme.getByTestId('connection-confirm-yes').click()
  await expect(payme.getByTestId('connection-disconnect')).toHaveCount(0)
  await expect(merchantInput).not.toHaveValue('e2e-merchant')

  const telegram = page.locator('[data-card="telegram"]')
  await telegram.getByTestId('connection-input').fill('not a token')
  await telegram.getByTestId('connection-save').click()
  await expect(telegram.getByTestId('connection-error')).toBeVisible()
})
