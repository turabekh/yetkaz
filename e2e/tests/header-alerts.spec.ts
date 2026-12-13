import { expect, test } from '@playwright/test'

test.use({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true })

test('the admin header fits a 360 px phone with the new-order badge, bell, language and sign-out', async ({ page }) => {
  const username = process.env.OWNER_USERNAME ?? ''
  const password = process.env.OWNER_PASSWORD ?? ''
  if (!username || !password) throw new Error('OWNER_USERNAME and OWNER_PASSWORD must be set in .env for the e2e smoke')
  await page.route('**/api/staff/orders/new', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ count: 128, orders: [{ id: 'e2e-order', number: 4321, created_at: '2026-12-13T05:00:00Z' }] }) })
  )
  await page.goto('/login')
  await page.getByTestId('username').fill(username)
  await page.getByTestId('password').fill(password)
  const loginResponse = page.waitForResponse((response) => response.url().endsWith('/api/auth/login'))
  await page.getByTestId('submit').click()
  const response = await loginResponse
  if (response.status() === 429) throw new Error('Owner login is throttled (auth.too_many_attempts); wait 15 minutes or restart py')
  expect(response.ok()).toBe(true)
  await expect(page).toHaveURL(/\/admin/)

  const badge = page.getByTestId('order-alerts-badge')
  await expect(badge).toBeVisible()
  await expect(page.getByTestId('order-alerts-count')).toHaveText('128')
  await expect(page.getByTestId('order-alerts-bell')).toBeVisible()
  await expect(page.getByTestId('sign-out')).toBeVisible()
  await expect(page.getByTestId('layout-title')).toBeVisible()

  const widths = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, inner: window.innerWidth }))
  expect(widths.scroll).toBeLessThanOrEqual(widths.inner)
  const box = await badge.boundingBox()
  expect(box).not.toBeNull()
  expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(360)
  const signOut = await page.getByTestId('sign-out').boundingBox()
  expect((signOut?.x ?? 0) + (signOut?.width ?? 0)).toBeLessThanOrEqual(360)
})
