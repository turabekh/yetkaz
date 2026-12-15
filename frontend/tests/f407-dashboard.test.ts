// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import AdminHomePage from '../src/ui/admin/AdminHomePage.vue'
import DashboardItemsPage from '../src/ui/admin/dashboard/DashboardItemsPage.vue'
import OrdersPage from '../src/ui/admin/orders/OrdersPage.vue'
import { messages } from '../src/core/i18n'
import type { DashboardApi, DashboardSummary } from '../src/core/api/dashboard'
import type { Me } from '../src/core/api/types'
import { dashboardLinks, durationMinutes, parseOrdersRouteQuery } from '../src/core/domain/dashboard'
import { useDashboardStore } from '../src/core/stores/dashboard'
import { useFlagsStore } from '../src/core/stores/flags'
import { useSessionStore } from '../src/core/stores/session'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const summary = (over: Partial<DashboardSummary> = {}): DashboardSummary => ({
  range: 'today', from: '2026-12-05', to: '2026-12-05', orders: 12, voice_orders: 3, voice_share: 25,
  revenue_online: 450000, revenue_instore: 1250000, revenue_total: 1700000,
  avg_pick_seconds: 330, pick_count: 8, avg_delivery_seconds: null, delivery_count: 0,
  stock_low: 4, stock_out: 2, stock_negative: 1, ...over
})

const durationItems = {
  range: '7d', from: '2026-11-29', to: '2026-12-05', metric: 'pick_time', count: 2, total_seconds: 600, avg_seconds: 300,
  items: [
    { order_id: 'o2', number: 102, start: '2026-12-05T05:00:00Z', end: '2026-12-05T05:06:00Z', seconds: 360, provider: null },
    { order_id: 'o1', number: 101, start: '2026-12-04T05:00:00Z', end: '2026-12-04T05:04:00Z', seconds: 240, provider: null }
  ]
}
const salesItems = {
  range: 'today', from: '2026-12-05', to: '2026-12-05', metric: 'instore_sales', count: 2, sales_count: 1, sales_total: 50000, returns_count: 1, returns_total: -8000, revenue_instore: 42000,
  items: [
    { kind: 'return', id: 'r1', number: 7, at: '2026-12-05T07:00:00Z', amount: -8000, cashier: 'Zara' },
    { kind: 'sale', id: 's1', number: 31, at: '2026-12-05T06:00:00Z', amount: 50000, cashier: 'Sam' }
  ]
}

type Handler = (url: string) => Response | undefined

function stubApi(handler: Handler = () => undefined) {
  const fetchFn = vi.fn(async (url: string) => {
    const handled = handler(url)
    if (handled) return handled
    if (url.startsWith('/api/admin/dashboard?')) return json(summary({ range: new URL(url, 'http://x').searchParams.get('range') as 'today' }))
    if (url.startsWith('/api/admin/dashboard/items?metric=pick_time')) return json(durationItems)
    if (url.startsWith('/api/admin/dashboard/items?metric=instore_sales')) return json(salesItems)
    if (url.startsWith('/api/admin/orders?')) return json({ items: [], next_cursor: null, counts_by_status: {} })
    if (url.startsWith('/api/admin/stock-alerts')) return json({ items: [] })
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const empty = { template: '<div />' }

async function mountPage(component: unknown, path: string, roles: string[] = ['owner']) {
  setActivePinia(createPinia())
  const session = useSessionStore()
  session.$patch({ status: 'signed_in', me: { id: 'u1', username: 'ali', full_name: 'Ali', roles } as unknown as Me })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin', name: 'admin-home', component: empty },
      { path: '/admin/orders', name: 'admin-orders', component: empty },
      { path: '/admin/orders/:id', name: 'admin-order', component: empty },
      { path: '/admin/stock', name: 'admin-stock', component: empty },
      { path: '/admin/dashboard/:metric', name: 'admin-dashboard-items', component: empty },
      { path: '/staff/pos/receipt/:kind(sale|return)/:id', name: 'staff-pos-receipt', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof AdminHomePage, {
    attachTo: document.body,
    global: {
      plugins: [createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), router, [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' }, StockAlertsWidget: { template: '<section><slot /></section>' }, HealthBadge: true }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

const href = (wrapper: Awaited<ReturnType<typeof mountPage>>['wrapper'], test: string) => {
  const el = wrapper.find(`[data-test="${test}"]`)
  return decodeURIComponent(el.attributes('href') ?? '')
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('dashboard core', () => {
  it('builds a link for every figure from the response range', () => {
    const links = dashboardLinks(summary({ range: '7d', from: '2026-11-29', to: '2026-12-05' }))
    expect(links.orders).toEqual({ name: 'admin-orders', query: { from: '2026-11-29', to: '2026-12-05' } })
    expect(links.voice.query).toEqual({ from: '2026-11-29', to: '2026-12-05', source: 'voice' })
    expect(links.revenueOnline.query).toEqual({ from: '2026-11-29', to: '2026-12-05', status: 'delivered' })
    expect(links.revenueInstore).toEqual({ name: 'admin-dashboard-items', params: { metric: 'instore_sales' }, query: { range: '7d' } })
    expect(links.pick.params).toEqual({ metric: 'pick_time' })
    expect(links.delivery.params).toEqual({ metric: 'delivery_time' })
    expect(links.stock('negative')).toEqual({ name: 'admin-stock', query: { filter: 'negative' } })
  })

  it('shows durations in whole minutes and null as null', () => {
    const cases: [number | null, number | null][] = [[null, null], [0, 0], [20, 1], [89, 1], [90, 2], [330, 6]]
    for (const [seconds, minutes] of cases) expect(durationMinutes(seconds)).toBe(minutes)
  })

  it('parses the orders route query and drops unknown values', () => {
    expect(parseOrdersRouteQuery({})).toBeNull()
    expect(parseOrdersRouteQuery({ q: 'x' })).toBeNull()
    expect(parseOrdersRouteQuery({ from: '2026-12-01', to: 'bad', status: ['delivered', 'nope', 'packed', 'delivered'], source: 'voice', payment_method: 'click' })).toEqual({
      statuses: ['delivered', 'packed'], from: '2026-12-01', to: null, source: 'voice', paymentMethod: 'click'
    })
    expect(parseOrdersRouteQuery({ status: 'delivered', source: 'fax', payment_method: 'gold' })).toEqual({ statuses: ['delivered'], from: null, to: null, source: null, paymentMethod: null })
  })

  it('drops impossible calendar dates from the orders route query', () => {
    const parsed = parseOrdersRouteQuery({ from: '2026-13-45', to: '2026-02-30' })
    expect([parsed?.from, parsed?.to]).toEqual([null, null])
    expect(parseOrdersRouteQuery({ from: '2028-02-29' })?.from).toBe('2028-02-29')
  })

  it('ignores an older range response that arrives last', async () => {
    setActivePinia(createPinia())
    const store = useDashboardStore()
    const resolvers: Record<string, (value: DashboardSummary) => void> = {}
    const client = { summary: (range: string) => new Promise<DashboardSummary>((resolve) => { resolvers[range] = resolve }), items: vi.fn() } as unknown as DashboardApi
    const first = store.setRange('today', client)
    const second = store.setRange('7d', client)
    resolvers['7d']?.(summary({ range: '7d', orders: 70 }))
    await second
    resolvers.today?.(summary({ orders: 1 }))
    await first
    expect(store.summary?.orders).toBe(70)
    expect(store.range).toBe('7d')
  })

  it('a session reset clears the figures and drops a pending response', async () => {
    setActivePinia(createPinia())
    const store = useDashboardStore()
    let resolve: (value: DashboardSummary) => void = () => undefined
    const client = { summary: () => new Promise<DashboardSummary>((r) => { resolve = r }), items: vi.fn() } as unknown as DashboardApi
    store.summary = summary({ orders: 99 })
    const pending = store.load(client)
    store.resetForSession()
    resolve(summary({ orders: 5 }))
    await pending
    expect(store.summary).toBeNull()
    expect(store.state).toBe('idle')
  })
})

describe('owner dashboard page', () => {
  it('hides the voice orders card while the voice.orders flag is off', async () => {
    stubApi()
    const { wrapper } = await mountPage(AdminHomePage, '/admin')
    expect(wrapper.find('[data-test="dash-orders"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="dash-voice"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain(messages.en.dashboard.voiceShare)
    useFlagsStore().apply('voice.orders', false)
    await flushPromises()
    expect(wrapper.find('[data-test="dash-voice"]').exists()).toBe(false)
  })

  it('shows the period as a friendly day or day range', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-05T07:00:00Z'))
    stubApi((url) => (url === '/api/admin/dashboard?range=7d' ? json(summary({ range: '7d', from: '2026-11-29', orders: 80 })) : undefined))
    const { wrapper } = await mountPage(AdminHomePage, '/admin')
    expect(wrapper.get('[data-test="dash-period"]').text()).toBe('Today')
    await wrapper.get('[data-test="dash-range-7d"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="dash-period"]').text()).toBe(`29 ${messages.en.dates.month.m11} – Today`)
    vi.useRealTimers()
  })

  it('shows every figure with a link to the list it came from', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(AdminHomePage, '/admin')
    expect(fetchFn.mock.calls.map(([url]) => url)).toContain('/api/admin/dashboard?range=today')
    expect(wrapper.find('[data-test="dash-orders-value"]').text()).toBe('12')
    expect(wrapper.find('[data-test="dash-revenue-total"]').text()).toBe('1 700 000 soʻm'.replace('soʻm', messages.en.money.unit))
    expect(wrapper.find('[data-test="dash-revenue-online"]').text()).toContain('450 000')
    expect(wrapper.find('[data-test="dash-revenue-instore"]').text()).toContain('1 250 000')
    expect(wrapper.find('[data-test="dash-pick-value"]').text()).toBe('6 min')
    expect(wrapper.find('[data-test="dash-delivery-value"]').text()).toBe('—')
    expect(wrapper.find('[data-test="dash-voice"]').exists()).toBe(false)
    useFlagsStore().apply('voice.orders', true)
    await flushPromises()
    expect(wrapper.find('[data-test="dash-voice-value"]').text()).toBe('25%')
    expect(wrapper.findAll('[data-test="dash-stock"]').length).toBe(1)
    expect(wrapper.find('[data-test="dash-stock-low"]').text()).toContain('4')
    expect(wrapper.find('[data-test="dash-stock-out"]').text()).toContain('2')
    expect(wrapper.find('[data-test="dash-stock-negative"]').text()).toContain('1')

    expect(href(wrapper, 'dash-orders')).toBe('/admin/orders?from=2026-12-05&to=2026-12-05')
    expect(href(wrapper, 'dash-voice')).toBe('/admin/orders?from=2026-12-05&to=2026-12-05&source=voice')
    expect(href(wrapper, 'dash-revenue-online')).toBe('/admin/orders?from=2026-12-05&to=2026-12-05&status=delivered')
    expect(href(wrapper, 'dash-revenue-instore')).toBe('/admin/dashboard/instore_sales?range=today')
    expect(href(wrapper, 'dash-pick')).toBe('/admin/dashboard/pick_time?range=today')
    expect(href(wrapper, 'dash-delivery')).toBe('/admin/dashboard/delivery_time?range=today')
    expect(href(wrapper, 'dash-stock-low')).toBe('/admin/stock?filter=low')
    expect(href(wrapper, 'dash-stock-out')).toBe('/admin/stock?filter=out')
    expect(href(wrapper, 'dash-stock-negative')).toBe('/admin/stock?filter=negative')
  })

  it('switches to 7 days and links carry the new range', async () => {
    const fetchFn = stubApi((url) => (url === '/api/admin/dashboard?range=7d' ? json(summary({ range: '7d', from: '2026-11-29', orders: 80 })) : undefined))
    const { wrapper } = await mountPage(AdminHomePage, '/admin')
    await wrapper.find('[data-test="dash-range-7d"]').trigger('click')
    await flushPromises()
    expect(fetchFn.mock.calls.map(([url]) => url)).toContain('/api/admin/dashboard?range=7d')
    expect(wrapper.find('[data-test="dash-range-7d"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.find('[data-test="dash-orders-value"]').text()).toBe('80')
    expect(href(wrapper, 'dash-orders')).toBe('/admin/orders?from=2026-11-29&to=2026-12-05')
    expect(href(wrapper, 'dash-pick')).toBe('/admin/dashboard/pick_time?range=7d')
  })

  it('shows an error with retry when the figures fail to load', async () => {
    stubApi((url) => (url.startsWith('/api/admin/dashboard?') ? fail('internal', 500) : undefined))
    const { wrapper } = await mountPage(AdminHomePage, '/admin')
    expect(wrapper.find('[data-test="dash-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="dash-orders"]').exists()).toBe(false)
  })

  it('an operator does not see or request the dashboard', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(AdminHomePage, '/admin', ['operator'])
    expect(wrapper.find('[data-test="dashboard"]').exists()).toBe(false)
    expect(fetchFn.mock.calls.some(([url]) => url.startsWith('/api/admin/dashboard'))).toBe(false)
  })
})

describe('orders list opened from a dashboard link', () => {
  it('loads with the same filters as the link', async () => {
    const fetchFn = stubApi()
    const { wrapper, router } = await mountPage(OrdersPage, '/admin/orders?from=2026-11-29&to=2026-12-05&status=delivered&source=voice&payment_method=cash')
    expect(router.currentRoute.value.query).toEqual({})
    const call = fetchFn.mock.calls.map(([url]) => url).find((url) => url.startsWith('/api/admin/orders?'))
    const params = new URLSearchParams((call ?? '').split('?')[1])
    expect(params.getAll('status')).toEqual(['delivered'])
    expect(params.get('from')).toBe('2026-11-29')
    expect(params.get('to')).toBe('2026-12-05')
    expect(params.get('source')).toBe('voice')
    expect(params.get('payment_method')).toBe('cash')
    expect(wrapper.find('[data-test="orders-chip-delivered"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.find('[data-test="orders-range-custom"]').text()).toBe('2026-11-29 – 2026-12-05')
    expect((wrapper.find('[data-test="orders-source"]').element as HTMLSelectElement).value).toBe('voice')
  })
})

describe('dashboard drill-down page', () => {
  it('lists pick times with the average on top and links each order', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(DashboardItemsPage, '/admin/dashboard/pick_time?range=7d')
    expect(fetchFn.mock.calls.map(([url]) => url)).toContain('/api/admin/dashboard/items?metric=pick_time&range=7d')
    expect(wrapper.find('[data-test="items-average"]').text()).toBe('5 min')
    expect(wrapper.find('[data-test="items-count"]').text()).toBe('2')
    const rows = wrapper.findAll('[data-test="items-row"]')
    expect(rows).toHaveLength(2)
    expect(rows[0]?.attributes('href')).toBe('/admin/orders/o2')
    expect(rows[0]?.text()).toContain('#102')
    expect(rows[0]?.find('[data-test="items-row-duration"]').text()).toBe('6 min')
  })

  it('lists in-store sales and returns with totals and receipt links', async () => {
    stubApi()
    const { wrapper } = await mountPage(DashboardItemsPage, '/admin/dashboard/instore_sales?range=today')
    expect(wrapper.find('[data-test="items-revenue"]').text()).toContain('42 000')
    expect(wrapper.find('[data-test="items-returns-total"]').text()).toContain('-8 000')
    const rows = wrapper.findAll('[data-test="items-row"]')
    expect(rows[0]?.attributes('href')).toBe('/staff/pos/receipt/return/r1')
    expect(rows[0]?.text()).toContain('Return #7')
    expect(rows[1]?.attributes('href')).toBe('/staff/pos/receipt/sale/s1')
  })

  it('shows an error after a failed load and an unknown metric message', async () => {
    stubApi((url) => (url.startsWith('/api/admin/dashboard/items') ? fail('internal', 500) : undefined))
    const { wrapper } = await mountPage(DashboardItemsPage, '/admin/dashboard/pick_time?range=today')
    expect(wrapper.find('[data-test="items-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="items-row"]').exists()).toBe(false)
    const other = await mountPage(DashboardItemsPage, '/admin/dashboard/nope')
    expect(other.wrapper.find('[data-test="items-unknown"]').exists()).toBe(true)
  })
})
