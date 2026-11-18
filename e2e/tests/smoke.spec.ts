import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const settingKey = 'order.min_total'
const settingUrl = `/api/admin/settings/${encodeURIComponent(settingKey)}`

type SettingSnapshot = { overridden: boolean; value: unknown }

function ownerCredentials(): { username: string; password: string } {
  const username = process.env.OWNER_USERNAME ?? ''
  const password = process.env.OWNER_PASSWORD ?? ''
  if (!username || !password) throw new Error('OWNER_USERNAME and OWNER_PASSWORD must be set in .env for the e2e smoke')
  return { username, password }
}

async function logInAsOwner(page: Page): Promise<void> {
  const { username, password } = ownerCredentials()
  await page.goto('/login')
  await page.getByTestId('username').fill(username)
  await page.getByTestId('password').fill(password)
  const loginResponse = page.waitForResponse((response) => response.url().endsWith('/api/auth/login'))
  await page.getByTestId('submit').click()
  const response = await loginResponse
  if (response.status() === 429) throw new Error('Owner login is throttled (auth.too_many_attempts); wait 15 minutes or restart py')
  if (!response.ok()) throw new Error(`Owner login failed with HTTP ${response.status()}; check OWNER_USERNAME/OWNER_PASSWORD and run make seed`)
  await expect(page).toHaveURL(/\/admin/)
}

async function readSetting(request: APIRequestContext): Promise<SettingSnapshot> {
  const response = await request.get('/api/admin/settings')
  expect(response.status()).toBe(200)
  const body = (await response.json()) as { items: Array<{ key: string; overridden: boolean; value: unknown }> }
  const item = body.items.find((entry) => entry.key === settingKey)
  if (!item) throw new Error(`${settingKey} is not registered`)
  return { overridden: item.overridden, value: item.value }
}

async function restoreSetting(request: APIRequestContext, before: SettingSnapshot): Promise<void> {
  const response = before.overridden
    ? await request.put(settingUrl, { data: { value: before.value } })
    : await request.delete(settingUrl)
  expect(response.status()).toBe(200)
  expect(await readSetting(request)).toEqual(before)
}

test.describe('phase 0 smoke', () => {
  let before: SettingSnapshot | null = null

  test.afterEach(async ({ page }) => {
    if (before) await restoreSetting(page.request, before)
    before = null
  })

  test('owner signs in, changes a setting and finds it in the audit log', async ({ page }) => {
    await logInAsOwner(page)
    before = await readSetting(page.request)
    const newValue = String(100_000 + (Date.now() % 9_000_000))

    await page.goto('/admin/settings')
    await expect(page).toHaveURL(/\/admin\/settings/)
    const row = page.locator(`[data-test="setting-row"][data-key="${settingKey}"]`)
    await row.getByTestId('setting-input').fill(newValue)
    await row.getByTestId('setting-save').click()
    await expect(row.getByTestId('setting-saved')).toBeVisible()
    await expect(row.getByTestId('setting-input')).toHaveValue(newValue)

    await page.goto('/admin/audit')
    await page.getByTestId('filter-action').selectOption('settings.update')
    await page.getByTestId('filter-entity').selectOption('setting')
    await page.getByTestId('filter-apply').click()
    const auditRow = page.getByTestId('data-row').filter({ hasText: 'settings.update' }).filter({ hasText: settingKey }).first()
    await auditRow.click()

    const diff = page.getByTestId('audit-diff')
    await expect(diff).toBeVisible()
    await expect(diff).toContainText(settingKey)
    await expect(diff.locator('[data-test="diff-row"][data-path="value"]')).toContainText(newValue)
  })
})
