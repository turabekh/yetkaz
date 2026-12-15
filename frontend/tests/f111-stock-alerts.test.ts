// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import AdminHomePage from '../src/ui/admin/AdminHomePage.vue'
import StockPage from '../src/ui/admin/stock/StockPage.vue'
import { messages } from '../src/core/i18n'
import { alertPollAttempts, alertPollIntervalMs, expiryMessage, formatExpiryDate } from '../src/core/domain/stockAlerts'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const lowItem = (i: number, over: Record<string, unknown> = {}) => ({
  product_id: `l${i}`, name_uz: `Shakar ${i}`, name_ru: `Сахар ${i}`, unit: 'kg', on_hand: '2.000', available: '1.500', threshold: '5.000', status: 'low', ...over
})
const expItem = (i: number, over: Record<string, unknown> = {}) => ({
  product_id: `e${i}`, name_uz: `Sut ${i}`, name_ru: `Молоко ${i}`, unit: 'piece', expiry_date: '2026-11-20', qty: '4.000', days_left: 2, ...over
})
const run = { id: 'r1', generated_at: '2026-11-18T03:00:00Z', low_count: 12, expiring_count: 2 }
const alerts = {
  run,
  low: [lowItem(0, { status: 'out', available: '0.000', on_hand: '0.000' }), ...Array.from({ length: 11 }, (_, i) => lowItem(i + 1))],
  expiring: [expItem(0, { days_left: -3, expiry_date: '2026-11-15' }), expItem(1)]
}

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubApi(handler: Handler = () => undefined) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = handler(url, init)
    if (handled) return handled
    if (url === '/api/health') return json({ status: 'ok', version: '0.1.0' })
    if (url === '/api/admin/stock/alerts') return json(alerts)
    if (url === '/api/admin/categories') return json({ items: [] })
    if (url.startsWith('/api/admin/stock?')) return json({ summary: { products: 0, low: 0, out: 0, negative: 0, stock_value: 0, products_without_cost: 0 }, items: [], next_cursor: null })
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const calls = (fetchFn: ReturnType<typeof stubApi>, url: string) => fetchFn.mock.calls.filter(([u]) => u === url).length

async function mountPage(component: unknown, path = '/admin', locale = 'en') {
  setActivePinia(createPinia())
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin', name: 'admin-home', component: empty },
      { path: '/admin/stock', name: 'admin-stock', component: empty },
      { path: '/admin/stock/:productId/history', name: 'admin-stock-history', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof AdminHomePage, {
    attachTo: document.body,
    global: {
      plugins: [createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), router, [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, HealthBadge: true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

describe('F-111 stock alerts helpers', () => {
  it('describes expired, today and future batches', () => {
    expect(expiryMessage(expItem(0, { days_left: -3 }) as never)).toEqual({ key: 'stockAlerts.expiredAgo', count: 3 })
    expect(expiryMessage(expItem(0, { days_left: 0 }) as never)).toEqual({ key: 'stockAlerts.expiresToday', count: 0 })
    expect(expiryMessage(expItem(0, { days_left: 5 }) as never)).toEqual({ key: 'stockAlerts.daysLeft', count: 5 })
  })

  it('formats an expiry date without shifting the day', () => {
    expect(formatExpiryDate('2026-11-20', 'en')).toBe('20/11/2026')
  })
})

describe('F-111 admin home stock alerts widget', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('renders both cards with counts, at most ten rows, status words and Tashkent time', async () => {
    stubApi()
    const { wrapper } = await mountPage(AdminHomePage)
    expect(wrapper.get('[data-test="alerts-low"]').text()).toContain('Low stock')
    expect(wrapper.get('[data-test="alerts-expiring"]').text()).toContain('Expiring soon')
    expect(wrapper.get('[data-test="alerts-low-count"]').text()).toBe('12')
    expect(wrapper.get('[data-test="alerts-expiring-count"]').text()).toBe('2')
    expect(wrapper.findAll('[data-test="alerts-low-row"]')).toHaveLength(10)
    const statuses = wrapper.findAll('[data-test="alerts-low-status"]').map((s) => s.text())
    expect(statuses[0]).toBe(messages.en.stockOverview.status.out)
    expect(statuses[1]).toBe(messages.en.stockOverview.status.low)
    expect(wrapper.findAll('[data-test="alerts-low-qty"]')[1]?.text()).toBe('1,5 kg of 5 kg')
    const expiring = wrapper.findAll('[data-test="alerts-expiring-row"]')
    expect(expiring[0]?.get('[data-test="alerts-expiring-status"]').text()).toBe('expired 3 days ago')
    expect(expiring[1]?.get('[data-test="alerts-expiring-status"]').text()).toBe('2 days left')
    expect(expiring[1]?.get('[data-test="alerts-expiring-qty"]').text()).toBe('4, until 20/11/2026')
    expect(wrapper.get('[data-test="alerts-generated"]').text()).toMatch(/18.*08:00$/)
    expect(wrapper.get('[data-test="alerts-run"]').attributes('aria-label')).toBe(messages.en.stockAlerts.runNow)
  })

  it('shows Uzbek card titles and names in the UI locale', async () => {
    stubApi()
    const { wrapper } = await mountPage(AdminHomePage, '/admin', 'uz')
    expect(wrapper.get('[data-test="alerts-low"]').text()).toContain('Kam qoldi')
    expect(wrapper.get('[data-test="alerts-expiring"]').text()).toContain('Muddati yaqin')
    expect(wrapper.findAll('[data-test="alerts-name"]')[0]?.text()).toBe('Shakar 0')
    wrapper.unmount()
    stubApi()
    const ru = await mountPage(AdminHomePage, '/admin', 'ru')
    expect(ru.wrapper.findAll('[data-test="alerts-name"]')[0]?.text()).toBe('Сахар 0')
  })

  it('links names to product history and Show all to the stock page', async () => {
    stubApi()
    const { wrapper } = await mountPage(AdminHomePage)
    expect(wrapper.findAll('[data-test="alerts-name"]')[0]?.attributes('href')).toBe('/admin/stock/l0/history')
    expect(wrapper.get('[data-test="alerts-show-all"]').attributes('href')).toBe('/admin/stock')
  })

  it('shows the empty state when no run exists yet', async () => {
    stubApi((url) => (url === '/api/admin/stock/alerts' ? json({ run: null, low: [], expiring: [] }) : undefined))
    const { wrapper } = await mountPage(AdminHomePage)
    expect(wrapper.get('[data-test="alerts-empty"]').text()).toContain(messages.en.stockAlerts.noRun)
    expect(wrapper.find('[data-test="alerts-low"]').exists()).toBe(false)
  })

  it('shows an error with retry when loading fails', async () => {
    let failing = true
    const fetchFn = stubApi((url) => (url === '/api/admin/stock/alerts' && failing ? fail('internal', 500) : undefined))
    const { wrapper } = await mountPage(AdminHomePage)
    expect(wrapper.get('[data-test="alerts-error"]').text()).toContain(messages.en.stockAlerts.loadError)
    expect(wrapper.find('[data-test="alerts-low"]').exists()).toBe(false)
    failing = false
    await wrapper.get('[data-test="alerts-retry"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, '/api/admin/stock/alerts')).toBe(2)
    expect(wrapper.find('[data-test="alerts-low"]').exists()).toBe(true)
  })

  it('runs now, says queued, then refetches until the run changes', async () => {
    vi.useFakeTimers()
    let current = alerts
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/stock/alerts/run' && init?.method === 'POST') return json({ queued: true }, 202)
      if (url === '/api/admin/stock/alerts') return json(current)
      return undefined
    })
    const { wrapper } = await mountPage(AdminHomePage)
    await wrapper.get('[data-test="alerts-run"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="alerts-run-result"]').text()).toBe(messages.en.stockAlerts.queued)
    expect(calls(fetchFn, '/api/admin/stock/alerts')).toBe(1)
    await vi.advanceTimersByTimeAsync(alertPollIntervalMs)
    expect(calls(fetchFn, '/api/admin/stock/alerts')).toBe(2)
    current = { ...alerts, run: { ...run, id: 'r2', low_count: 3 } }
    await vi.advanceTimersByTimeAsync(alertPollIntervalMs)
    expect(calls(fetchFn, '/api/admin/stock/alerts')).toBe(3)
    expect(wrapper.get('[data-test="alerts-low-count"]').text()).toBe('3')
    expect(wrapper.find('[data-test="alerts-run-result"]').exists()).toBe(false)
    await vi.advanceTimersByTimeAsync(alertPollIntervalMs * 3)
    expect(calls(fetchFn, '/api/admin/stock/alerts')).toBe(3)
  })

  it('says already queued when a manual run is pending', async () => {
    stubApi((url) => (url === '/api/admin/stock/alerts/run' ? json({ queued: false }, 202) : undefined))
    const { wrapper } = await mountPage(AdminHomePage)
    await wrapper.get('[data-test="alerts-run"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="alerts-run-result"]').text()).toBe(messages.en.stockAlerts.alreadyQueued)
  })

  it('shows a failure when run now is refused and keeps the lists', async () => {
    stubApi((url) => (url === '/api/admin/stock/alerts/run' ? fail('forbidden', 403) : undefined))
    const { wrapper } = await mountPage(AdminHomePage)
    await wrapper.get('[data-test="alerts-run"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="alerts-run-result"]').text()).toBe(messages.en.stockAlerts.runFailed)
    expect(wrapper.findAll('[data-test="alerts-low-row"]')).toHaveLength(10)
  })

  it('stops polling on unmount and polls a bounded number of times', async () => {
    vi.useFakeTimers()
    const fetchFn = stubApi((url) => (url === '/api/admin/stock/alerts/run' ? json({ queued: true }, 202) : undefined))
    const { wrapper } = await mountPage(AdminHomePage)
    await wrapper.get('[data-test="alerts-run"]').trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(alertPollIntervalMs)
    expect(calls(fetchFn, '/api/admin/stock/alerts')).toBe(2)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(alertPollIntervalMs * alertPollAttempts)
    expect(calls(fetchFn, '/api/admin/stock/alerts')).toBe(2)
  })

  it('stops after the poll limit when the run never changes', async () => {
    vi.useFakeTimers()
    const fetchFn = stubApi((url) => (url === '/api/admin/stock/alerts/run' ? json({ queued: true }, 202) : undefined))
    const { wrapper } = await mountPage(AdminHomePage)
    await wrapper.get('[data-test="alerts-run"]').trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(alertPollIntervalMs * (alertPollAttempts + 3))
    expect(calls(fetchFn, '/api/admin/stock/alerts')).toBe(1 + alertPollAttempts)
  })
})

describe('F-111 stock page honours the filter query', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('loads the low filter and marks its chip when opened with ?filter=low', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(StockPage, '/admin/stock?filter=low')
    const urls = fetchFn.mock.calls.map(([u]) => u).filter((u) => u.startsWith('/api/admin/stock?'))
    expect(urls).toEqual(['/api/admin/stock?filter=low&limit=50'])
    expect(wrapper.get('[data-test="stock-chip-low"]').attributes('aria-pressed')).toBe('true')
  })

  it('ignores an unknown filter value', async () => {
    const fetchFn = stubApi()
    await mountPage(StockPage, '/admin/stock?filter=bogus')
    const urls = fetchFn.mock.calls.map(([u]) => u).filter((u) => u.startsWith('/api/admin/stock?'))
    expect(urls).toEqual(['/api/admin/stock?filter=all&limit=50'])
  })
})
