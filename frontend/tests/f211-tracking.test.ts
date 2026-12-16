// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import OrderPage from '../src/ui/customer/orders/OrderPage.vue'
import OrdersPage from '../src/ui/customer/orders/OrdersPage.vue'
import AdminOrderPage from '../src/ui/admin/orders/OrderPage.vue'
import SettingRow from '../src/ui/admin/SettingRow.vue'
import { messages } from '../src/core/i18n'
import { createVisiblePoller, trackingOf } from '../src/core/domain/orderTracking'
import { groupSettings } from '../src/core/domain/settings'
import type { Order, OrderStatus, OrderTimelineEntry } from '../src/core/api/orders'
import { makeSetting } from './settingFactory'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const entry = (status: OrderStatus, at: string, reason: string | null = null): OrderTimelineEntry => ({ status, at, reason })

function order(status: OrderStatus, timeline: OrderTimelineEntry[] = [entry('confirmed', '2026-11-19T05:30:00Z')], version = String(timeline.length)): Order {
  return {
    id: 'o1', number: 101, status, placed_at: '2026-11-19T05:30:00Z', timeline, version,
    substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
    address: { lat: '40.78', lng: '72.34', landmark: 'Bazaar', street: null, house: null, phone: '+998901234567', label: null },
    delivery_zone_name: null, subtotal: 10000, delivery_fee: 0, total: 10000, note: null, items: []
  }
}

let visibility: DocumentVisibilityState = 'visible'
function setVisibility(value: DocumentVisibilityState) {
  visibility = value
  document.dispatchEvent(new Event('visibilitychange'))
}

beforeEach(() => {
  visibility = 'visible'
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility })
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  document.body.innerHTML = ''
})

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }

async function mountCustomer(component: unknown, path: string, locale = 'uz') {
  setActivePinia(createPinia())
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: empty },
      { path: '/orders', name: 'customer-orders', component: empty },
      { path: '/orders/:id', name: 'customer-order', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof OrderPage, {
    attachTo: document.body,
    global: { plugins: [createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), router, [Quasar, {}]], stubs }
  })
  await flushPromises()
  return wrapper
}

type Server = { full: Order; status: () => { status: OrderStatus; version: string } }

function stubServer(server: Server) {
  const fetchFn = vi.fn(async (url: string) => {
    if (url === '/api/orders/o1') return json(server.full)
    if (url.startsWith('/api/orders/o1/status')) {
      const since = new URL(url, 'http://x').searchParams.get('since_version')
      const now = server.status()
      return json({ ...now, changed: since !== now.version })
    }
    if (url === '/api/checkout/options') return json({ payment_methods: ['cash'], transfer_card: null, min_total: 0, ordering_enabled: true, substitution_policies: [], default_address: null })
    return json({ code: 'internal', message: 'x', fields: null }, 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const statusCalls = (fetchFn: ReturnType<typeof stubServer>) => fetchFn.mock.calls.filter(([url]) => String(url).includes('/status')).length
const fullCalls = (fetchFn: ReturnType<typeof stubServer>) => fetchFn.mock.calls.filter(([url]) => url === '/api/orders/o1').length

async function advance(ms: number) {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

describe('tracking steps', () => {
  const cases: { status: OrderStatus; states: string[]; special: string | null }[] = [
    { status: 'confirmed', states: ['current', 'upcoming', 'upcoming', 'upcoming', 'upcoming'], special: null },
    { status: 'picking', states: ['done', 'current', 'upcoming', 'upcoming', 'upcoming'], special: null },
    { status: 'awaiting_customer', states: ['done', 'current', 'upcoming', 'upcoming', 'upcoming'], special: 'awaiting_customer' },
    { status: 'packed', states: ['done', 'done', 'current', 'upcoming', 'upcoming'], special: null },
    { status: 'out_for_delivery', states: ['done', 'done', 'done', 'current', 'upcoming'], special: null },
    { status: 'delivery_failed', states: ['done', 'done', 'done', 'current', 'upcoming'], special: 'delivery_failed' },
    { status: 'delivered', states: ['done', 'done', 'done', 'done', 'done'], special: null }
  ]
  for (const { status, states, special } of cases) {
    it(`marks steps for ${status}`, () => {
      const tracking = trackingOf(order(status))
      expect(tracking.steps.map((step) => step.state)).toEqual(states)
      expect(tracking.special?.status ?? null).toBe(special)
    })
  }

  it('keeps reached steps done and shows the reason when cancelled', () => {
    const tracking = trackingOf(order('cancelled', [entry('confirmed', '2026-11-19T05:30:00Z'), entry('picking', '2026-11-19T05:40:00Z'), entry('cancelled', '2026-11-19T05:50:00Z', 'Out of milk')]))
    expect(tracking.steps.map((step) => step.state)).toEqual(['done', 'done', 'upcoming', 'upcoming', 'upcoming'])
    expect(tracking.special).toMatchObject({ status: 'cancelled', reason: 'Out of milk' })
  })

  it('takes step times from the timeline', () => {
    const tracking = trackingOf(order('picking', [entry('confirmed', '2026-11-19T05:30:00Z'), entry('picking', '2026-11-19T05:41:00Z')]))
    expect(tracking.steps.map((step) => step.at)).toEqual(['2026-11-19T05:30:00Z', '2026-11-19T05:41:00Z', null, null, null])
  })
})

describe('customer order page', () => {
  it('shows the five Uzbek steps with the current one and its time', async () => {
    const server: Server = { full: order('picking', [entry('confirmed', '2026-11-19T05:30:00Z'), entry('picking', '2026-11-19T05:41:00Z')]), status: () => ({ status: 'picking', version: '2' }) }
    stubServer(server)
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    const steps = wrapper.findAll('[data-test="tracking-step"]')
    expect(steps.map((step) => step.find('[data-test="tracking-label"]').text())).toEqual(['Qabul qilindi', 'Yigʻilmoqda', 'Tayyor', 'Yoʻlda', 'Yetkazildi'])
    expect(steps.map((step) => step.attributes('data-state'))).toEqual(['done', 'current', 'upcoming', 'upcoming', 'upcoming'])
    expect(steps[1]!.attributes('aria-current')).toBe('step')
    expect(steps[1]!.text()).toContain('Hozir')
    expect(steps[1]!.find('[data-test="tracking-time"]').text()).toContain('10:41')
    expect(steps[2]!.find('[data-test="tracking-time"]').exists()).toBe(false)
    expect(wrapper.find('details').exists()).toBe(false)
    expect(wrapper.get('[data-test="order-tracking"]').text()).not.toContain('Barcha bosqichlar')
    expect(wrapper.get('[data-test="tracking-caption"]').text()).toBe('Buyurtma holati')
    expect(wrapper.get('[data-test="tracking-now-label"]').text()).toBe('Yigʻilmoqda')
    expect(wrapper.get('[data-test="tracking-sentence"]').text()).toBe('Mahsulotlaringizni yigʻyapmiz.')
    wrapper.unmount()
  })

  it.each([
    ['cancelled', 'Bekor qilindi'],
    ['delivery_failed', 'Yetkazib boʻlmadi'],
    ['awaiting_customer', 'Javobingiz kutilmoqda']
  ] as const)('shows the special state %s in words', async (status, word) => {
    const timeline = status === 'cancelled' ? [entry('confirmed', '2026-11-19T05:30:00Z'), entry('cancelled', '2026-11-19T05:50:00Z', 'Mahsulot tugadi')] : [entry('confirmed', '2026-11-19T05:30:00Z')]
    stubServer({ full: order(status, timeline), status: () => ({ status, version: String(timeline.length) }) })
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    const special = wrapper.find('[data-test="tracking-special"]')
    expect(special.text()).toContain(word)
    if (status === 'cancelled') expect(special.find('[data-test="tracking-reason"]').text()).toBe('Sabab: Mahsulot tugadi')
    wrapper.unmount()
  })

  it('polls every 10 s while visible and refetches the full order when it changed', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let current: { status: OrderStatus; version: string } = { status: 'confirmed', version: '1' }
    const server: Server = { full: order('confirmed'), status: () => current }
    const fetchFn = stubServer(server)
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    expect(statusCalls(fetchFn)).toBe(0)
    await advance(10_000)
    expect(statusCalls(fetchFn)).toBe(1)
    expect(fullCalls(fetchFn)).toBe(1)

    current = { status: 'picking', version: '2' }
    server.full = order('picking', [entry('confirmed', '2026-11-19T05:30:00Z'), entry('picking', '2026-11-19T05:41:00Z')])
    await advance(10_000)
    expect(statusCalls(fetchFn)).toBe(2)
    expect(fullCalls(fetchFn)).toBe(2)
    expect(wrapper.findAll('[data-test="tracking-step"]')[1]!.attributes('data-state')).toBe('current')
    expect(wrapper.find('[data-test="tracking-now-label"]').text()).toContain('Yigʻilmoqda')
    expect(String(fetchFn.mock.calls.filter(([url]) => String(url).includes('/status'))[1]![0])).toContain('since_version=1')
    wrapper.unmount()
  })

  it('pauses while hidden and polls again at once when visible', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const fetchFn = stubServer({ full: order('confirmed'), status: () => ({ status: 'confirmed', version: '1' }) })
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    setVisibility('hidden')
    await advance(60_000)
    expect(statusCalls(fetchFn)).toBe(0)
    setVisibility('visible')
    await flushPromises()
    expect(statusCalls(fetchFn)).toBe(1)
    await advance(10_000)
    expect(statusCalls(fetchFn)).toBe(2)
    wrapper.unmount()
  })

  it('stops polling at a terminal status', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let current: { status: OrderStatus; version: string } = { status: 'out_for_delivery', version: '4' }
    const server: Server = { full: order('out_for_delivery', [], '4'), status: () => current }
    const fetchFn = stubServer(server)
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    current = { status: 'delivered', version: '5' }
    server.full = order('delivered', [], '5')
    await advance(10_000)
    expect(wrapper.find('[data-test="tracking-now-label"]').text()).toContain('Yetkazildi')
    await advance(60_000)
    setVisibility('hidden')
    setVisibility('visible')
    await advance(60_000)
    expect(statusCalls(fetchFn)).toBe(1)
    wrapper.unmount()
  })

  it('does not poll a cancelled order', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const fetchFn = stubServer({ full: order('cancelled', [entry('cancelled', '2026-11-19T05:50:00Z', 'x')]), status: () => ({ status: 'cancelled', version: '1' }) })
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    await advance(60_000)
    expect(statusCalls(fetchFn)).toBe(0)
    wrapper.unmount()
  })

  it('stops polling and listening on unmount', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const fetchFn = stubServer({ full: order('confirmed'), status: () => ({ status: 'confirmed', version: '1' }) })
    const removeSpy = vi.spyOn(document, 'removeEventListener')
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    wrapper.unmount()
    await advance(60_000)
    setVisibility('hidden')
    setVisibility('visible')
    await flushPromises()
    expect(statusCalls(fetchFn)).toBe(0)
    expect(removeSpy.mock.calls.some(([type]) => type === 'visibilitychange')).toBe(true)
    removeSpy.mockRestore()
  })

  it('keeps the shown status after a failed poll and polls again', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let failing = true
    const fetchFn = vi.fn(async (url: string) => {
      if (url === '/api/orders/o1') return json(order('confirmed'))
      if (failing) return json({ code: 'internal', message: 'x', fields: null }, 500)
      return json({ status: 'confirmed', version: '1', changed: false })
    })
    vi.stubGlobal('fetch', fetchFn)
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    await advance(10_000)
    expect(wrapper.find('[data-test="tracking-now-label"]').text()).toContain('Qabul qilindi')
    failing = false
    await advance(10_000)
    expect(fetchFn.mock.calls.filter(([url]) => String(url).includes('/status')).length).toBe(2)
    wrapper.unmount()
  })
})

describe('status mismatch', () => {
  it('refetches the order when the polled status differs even if the version is unchanged', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let full = order('confirmed')
    const fetchFn = vi.fn(async (url: string) => {
      if (url === '/api/orders/o1') return json(full)
      return json({ status: 'picking', version: '1', changed: false })
    })
    vi.stubGlobal('fetch', fetchFn)
    const wrapper = await mountCustomer(OrderPage, '/orders/o1')
    full = order('picking')
    await advance(10_000)
    expect(fetchFn.mock.calls.filter(([url]) => url === '/api/orders/o1').length).toBe(2)
    expect(wrapper.find('[data-test="tracking-now-label"]').text()).toContain('Yigʻilmoqda')
    wrapper.unmount()
  })
})

describe('visible poller', () => {
  it('ignores a tick that resolves after stop', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let resolveTick: (value: boolean) => void = () => undefined
    const tick = vi.fn(() => new Promise<boolean>((resolve) => { resolveTick = resolve }))
    const poller = createVisiblePoller({ intervalMs: 1000, tick, source: document })
    poller.start()
    await vi.advanceTimersByTimeAsync(1000)
    poller.stop()
    resolveTick(true)
    await vi.advanceTimersByTimeAsync(5000)
    expect(tick).toHaveBeenCalledTimes(1)
  })
})

describe('customer orders list', () => {
  it('shows the status word for each order', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ items: [order('out_for_delivery')], next_cursor: null })))
    const wrapper = await mountCustomer(OrdersPage, '/orders', 'ru')
    expect(wrapper.find('[data-test="orders-status"]').text()).toContain('В пути')
    wrapper.unmount()
  })
})

const event = (id: string, notification: unknown) => ({
  id, at: '2026-11-19T05:30:00Z', from: 'confirmed', to: 'picking', event: 'start_picking', actor: null, note: null, notification
})
const adminDetail = {
  id: 'o1', number: 101, status: 'picking', placed_at: '2026-11-19T05:30:00Z', source: 'catalog', customer: { id: 'c1', name: 'Ali', phone: '+998901234567' },
  substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
  address: { lat: null, lng: null, landmark: 'Bazaar', street: null, house: null, phone: '+998901234567', label: null },
  delivery_zone_id: null, delivery_zone_name: null, subtotal: 10000, delivery_fee: 0, total: 10000, note: null, items: [],
  events: [
    event('e1', { status: 'sent', reason: null, sent_at: '2026-11-19T05:31:00Z' }),
    event('e2', { status: 'skipped', reason: 'no_telegram', sent_at: null }),
    event('e3', { status: 'failed', reason: 'Forbidden: bot was blocked by the user', sent_at: null }),
    event('e4', null)
  ],
  allowed_events: []
}

describe('admin order notifications', () => {
  it('shows each event notification status with its reason', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(adminDetail)))
    setActivePinia(createPinia())
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/admin/orders/:id', name: 'admin-order', component: { template: '<div />' } }, { path: '/admin/orders', name: 'admin-orders', component: { template: '<div />' } }] })
    await router.push('/admin/orders/o1')
    const wrapper = mount(AdminOrderPage, { attachTo: document.body, global: { plugins: [createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), router, [Quasar, {}]], stubs } })
    await flushPromises()
    const badges = wrapper.findAll('[data-test="timeline-notification"]')
    expect(badges.map((badge) => badge.attributes('data-status'))).toEqual(['sent', 'skipped', 'failed', 'pending'])
    expect(badges[0]!.text()).toContain('Message sent')
    expect(badges[1]!.text()).toContain('Message skipped')
    expect(badges[1]!.find('[data-test="timeline-notification-reason"]').text()).toBe('Customer has no Telegram')
    expect(badges[2]!.text()).toContain('Message failed')
    expect(badges[2]!.find('[data-test="timeline-notification-reason"]').text()).toBe('Forbidden: bot was blocked by the user')
    expect(badges[3]!.text()).toContain('Message queued')
    wrapper.unmount()
  })
})

describe('notification templates in settings', () => {
  const template = makeSetting({ key: 'notify.confirmed_uz', group: 'notifications', type: 'text', label: 'Confirmed (uz)', default: 'Buyurtmangiz №{number} qabul qilindi. Jami: {total} soʻm.', value: 'Buyurtmangiz №{number} qabul qilindi. Jami: {total} soʻm.', min: null, max: null })

  it('edits a long template in a textarea', () => {
    const wrapper = mount(SettingRow, {
      props: { setting: template, draft: String(template.value), canSave: false, pending: false, saved: false, localError: null, rowError: null },
      global: { plugins: [createI18n({ legacy: false, locale: 'en', messages }), [Quasar, {}]], stubs }
    })
    const input = wrapper.find('[data-test="setting-input"]')
    expect(input.element.tagName).toBe('TEXTAREA')
    expect((input.element as HTMLTextAreaElement).value).toContain('{number}')
  })

  it('groups templates under notifications after telegram', () => {
    const sections = groupSettings([template, makeSetting({ key: 'telegram.webapp_url', group: 'telegram' }), makeSetting()])
    expect(sections.map((section) => section.group)).toEqual(['orders', 'telegram', 'notifications'])
  })
})
