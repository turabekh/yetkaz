// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import OrdersPage from '../src/ui/admin/orders/OrdersPage.vue'
import OrderPage from '../src/ui/admin/orders/OrderPage.vue'
import { useSessionStore } from '../src/core/stores/session'
import { messages } from '../src/core/i18n'
import { adminOrderQueryString } from '../src/core/api/adminOrders'
import { useAdminOrdersStore } from '../src/core/stores/adminOrders'
import { mapLink, reasonValid, telLink } from '../src/core/domain/adminOrders'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const row = (id: string, over: Record<string, unknown> = {}) => ({
  id, number: 101, placed_at: '2026-11-19T05:30:00Z', status: 'confirmed', customer: { id: 'c1', name: 'Ali', phone: '+998901234567' },
  total: 125000, payment_method: 'cash', payment_status: 'unpaid', item_count: 3, source: 'catalog', ...over
})
const counts = { confirmed: 4, picking: 2, awaiting_customer: 0, packed: 1, out_for_delivery: 0, delivery_failed: 0, delivered: 9, cancelled: 1 }

const event = (id: string, over: Record<string, unknown> = {}) => ({
  id, at: '2026-11-19T05:30:00Z', from: null, to: 'confirmed', event: 'place', actor: { id: 'c1', name: 'Ali', roles: ['customer'] }, note: null, ...over
})
const detail = (over: Record<string, unknown> = {}) => ({
  id: 'o1', number: 101, status: 'confirmed', placed_at: '2026-11-19T05:30:00Z', source: 'catalog', customer: { id: 'c1', name: 'Ali', phone: '+998 90 123 45 67' },
  substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
  address: { lat: '40.7821', lng: '72.3442', landmark: 'Near the bazaar', street: 'Navoiy', house: '12', phone: '+998901234567', label: null },
  delivery_zone_id: 'z1', delivery_zone_name: 'Centre', subtotal: 115000, delivery_fee: 10000, total: 125000, note: 'Ring twice',
  items: [
    { id: 'i1', product_id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', requested_qty: '1.500', picked_qty: null, unit_price: 6000, line_total: 9000, status: 'pending' },
    { id: 'i2', product_id: 'p2', name_uz: 'Sut', name_ru: 'Молоко', unit: 'piece', requested_qty: '2.000', picked_qty: null, unit_price: 12000, line_total: 24000, status: 'pending' }
  ],
  events: [
    event('e2', { from: 'confirmed', to: 'picking', event: 'start_picking', actor: { id: 'u2', name: 'Zara', roles: ['admin'] }, note: 'Started early' }),
    event('e1')
  ],
  allowed_events: ['start_picking', 'cancel'],
  ...over
})

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubApi(handler: Handler = () => undefined) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = handler(url, init)
    if (handled) return handled
    if (url.startsWith('/api/admin/orders?')) return json({ items: [row('o1')], next_cursor: null, counts_by_status: counts })
    if (url === '/api/admin/orders/o1') return json(detail())
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const listCalls = (fetchFn: ReturnType<typeof stubApi>) =>
  fetchFn.mock.calls.map(([url]) => url).filter((url) => url.startsWith('/api/admin/orders?'))
const posts = (fetchFn: ReturnType<typeof stubApi>) =>
  fetchFn.mock.calls.filter(([, init]) => init?.method === 'POST').map(([url, init]) => [url, JSON.parse(String(init?.body))])

async function mountPage(component: unknown, path: string) {
  setActivePinia(createPinia())
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/orders', name: 'admin-orders', component: empty },
      { path: '/admin/orders/:id', name: 'admin-order', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof OrdersPage, {
    attachTo: document.body,
    global: {
      plugins: [createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), router, [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('admin order query', () => {
  it('builds repeated status params and only the filters that are set', () => {
    const query = adminOrderQueryString({
      statuses: ['picking', 'packed'], from: '2026-11-13', to: '2026-11-19', q: ' 101 ', source: 'catalog',
      paymentMethod: 'cash', paymentStatus: null, limit: 50, cursor: 'o9'
    })
    const params = new URLSearchParams(query)
    expect(params.getAll('status')).toEqual(['picking', 'packed'])
    expect(Object.fromEntries([...params.entries()].filter(([key]) => key !== 'status'))).toEqual({
      from: '2026-11-13', to: '2026-11-19', q: '101', source: 'catalog', payment_method: 'cash', limit: '50', cursor: 'o9'
    })
  })

  it('date presets use Tashkent days', async () => {
    const fetchFn = stubApi()
    setActivePinia(createPinia())
    const store = useAdminOrdersStore()
    await store.setPreset('last7', undefined, new Date('2026-11-18T20:30:00Z'))
    const params = new URLSearchParams(listCalls(fetchFn)[0]?.split('?')[1])
    expect([params.get('from'), params.get('to')]).toEqual(['2026-11-13', '2026-11-19'])
  })

  it('builds tel and map links', () => {
    expect(telLink('+998 90 123-45-67')).toBe('tel:+998901234567')
    expect(mapLink('40.78', '72.34')).toBe('https://www.openstreetmap.org/?mlat=40.78&mlon=72.34#map=17/40.78/72.34')
  })
})

describe('orders list page', () => {
  it('shows status counts on the chips and rows with status text', async () => {
    stubApi()
    const { wrapper } = await mountPage(OrdersPage, '/admin/orders')
    expect(wrapper.get('[data-test="orders-chip-confirmed"]').text()).toBe('New (4)')
    expect(wrapper.get('[data-test="orders-chip-delivered"]').text()).toBe('Delivered (9)')
    expect(wrapper.get('[data-test="order-number"]').text()).toBe('#101')
    expect(wrapper.get('[data-test="order-customer"]').text()).toContain('Ali')
    expect(wrapper.get('[data-test="order-phone"]').text()).toBe('+998901234567')
    expect(wrapper.get('[data-test="order-status"]').text()).toBe('New')
    expect(wrapper.get('[data-test="order-payment"]').text()).toBe('Cash')
    expect(wrapper.get('[data-test="order-items"]').text()).toBe('3 items')
    expect(wrapper.text()).not.toContain('All orders, newest first')
    expect(wrapper.find('th').exists()).toBe(false)
  })

  it('opens the order from the row, but the phone link calls without opening it', async () => {
    stubApi()
    const { wrapper, router } = await mountPage(OrdersPage, '/admin/orders')
    const phone = wrapper.get('[data-test="order-phone"]')
    expect(phone.attributes('href')).toBe('tel:+998901234567')
    phone.element.addEventListener('click', (event) => event.preventDefault())
    await phone.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('admin-orders')
    await wrapper.get('[data-test="order-row"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.params.id).toBe('o1')
  })

  it('marks an unpaid order with a word and a paid one with a labelled icon only', async () => {
    stubApi((url) => (url.startsWith('/api/admin/orders?') ? json({ items: [row('o1'), row('o2', { number: 102, payment_status: 'paid' })], next_cursor: null, counts_by_status: counts }) : undefined))
    const { wrapper } = await mountPage(OrdersPage, '/admin/orders')
    const rows = wrapper.findAll('[data-test="order-row"]')
    expect(rows[0]?.get('[data-test="order-unpaid"]').text()).toBe('Unpaid')
    expect(rows[1]?.find('[data-test="order-unpaid"]').exists()).toBe(false)
    expect(rows[1]?.get('[data-test="order-paid"]').attributes('aria-label')).toBe('Paid')
  })

  it('keeps the filters behind one labelled toggle with a count of active filters', async () => {
    stubApi()
    const { wrapper } = await mountPage(OrdersPage, '/admin/orders')
    const toggle = wrapper.get('[data-test="orders-filter-toggle"]')
    expect(toggle.attributes('aria-label')).toBe('Filters')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.get('[data-test="orders-filters"]').isVisible()).toBe(false)
    expect(wrapper.get('[data-test="orders-chips"]').isVisible()).toBe(true)
    expect(wrapper.find('[data-test="orders-filter-count"]').exists()).toBe(false)
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.get('[data-test="orders-filters"]').isVisible()).toBe(true)
    await wrapper.get('[data-test="orders-source"]').setValue('voice')
    await wrapper.get('[data-test="orders-payment-status"]').setValue('unpaid')
    await flushPromises()
    expect(wrapper.get('[data-test="orders-filter-count"]').text()).toBe('2')
    await toggle.trigger('click')
    expect(wrapper.get('[data-test="orders-filters"]').isVisible()).toBe(false)
    expect(wrapper.get('[data-test="orders-filter-count"]').text()).toBe('2')
  })

  it('filters by status, source and payment, and debounces search', async () => {
    vi.useFakeTimers()
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(OrdersPage, '/admin/orders')
    await wrapper.get('[data-test="orders-chip-picking"]').trigger('click')
    await wrapper.get('[data-test="orders-source"]').setValue('voice')
    await wrapper.get('[data-test="orders-payment-method"]').setValue('transfer')
    await wrapper.get('[data-test="orders-search"]').setValue('Ali')
    await wrapper.get('[data-test="orders-search"]').setValue('Ali V')
    await flushPromises()
    const before = listCalls(fetchFn).length
    vi.advanceTimersByTime(300)
    await flushPromises()
    const calls = listCalls(fetchFn)
    expect(calls.length).toBe(before + 1)
    const params = new URLSearchParams(calls.at(-1)?.split('?')[1])
    expect(params.getAll('status')).toEqual(['picking'])
    expect(params.get('source')).toBe('voice')
    expect(params.get('payment_method')).toBe('transfer')
    expect(params.get('q')).toBe('Ali V')
    expect(wrapper.get('[data-test="orders-chip-picking"]').attributes('aria-pressed')).toBe('true')
  })

  it('loads more with the cursor and appends rows', async () => {
    const fetchFn = stubApi((url) => {
      if (url.includes('cursor=o1')) return json({ items: [row('o0', { number: 100 })], next_cursor: null, counts_by_status: counts })
      if (url.startsWith('/api/admin/orders?')) return json({ items: [row('o1')], next_cursor: 'o1', counts_by_status: counts })
      return undefined
    })
    const { wrapper } = await mountPage(OrdersPage, '/admin/orders')
    await wrapper.get('[data-test="orders-more"]').trigger('click')
    await flushPromises()
    expect(listCalls(fetchFn).at(-1)).toContain('cursor=o1')
    expect(wrapper.findAll('[data-test="order-number"]').map((cell) => cell.text())).toEqual(['#101', '#100'])
    expect(wrapper.find('[data-test="orders-more"]').exists()).toBe(false)
  })

  it('ignores a stale response that arrives after a newer filter', async () => {
    let resolveFirst: (value: Response) => void = () => undefined
    const first = new Promise<Response>((resolve) => { resolveFirst = resolve })
    let call = 0
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      call += 1
      if (call === 1) return first
      if (url.includes('status=packed')) return json({ items: [row('o5', { number: 105, status: 'packed' })], next_cursor: null, counts_by_status: counts })
      return json({ items: [], next_cursor: null, counts_by_status: counts })
    }))
    const { wrapper } = await mountPage(OrdersPage, '/admin/orders')
    await wrapper.get('[data-test="orders-chip-packed"]').trigger('click')
    await flushPromises()
    resolveFirst(json({ items: [row('o1')], next_cursor: null, counts_by_status: counts }))
    await flushPromises()
    expect(wrapper.findAll('[data-test="order-number"]').map((cell) => cell.text())).toEqual(['#105'])
  })

  it('shows the error state with retry, and the empty state', async () => {
    stubApi((url) => (url.startsWith('/api/admin/orders?') ? fail('internal', 500) : undefined))
    const failed = await mountPage(OrdersPage, '/admin/orders')
    expect(failed.wrapper.get('[data-test="orders-error"]').text()).toContain('Could not load orders.')
    failed.wrapper.unmount()
    stubApi((url) => (url.startsWith('/api/admin/orders?') ? json({ items: [], next_cursor: null, counts_by_status: counts }) : undefined))
    const empty = await mountPage(OrdersPage, '/admin/orders')
    expect(empty.wrapper.find('[data-test="orders-empty"]').exists()).toBe(true)
  })
})

describe('order page', () => {
  it('renders header, customer, address, items with units and the timeline newest first', async () => {
    stubApi()
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    expect(wrapper.get('[data-test="page-title"]').text()).toBe('Order #101')
    expect(wrapper.find('[data-test="staff-chat-open"]').exists()).toBe(false)
    useSessionStore().$patch({ status: 'signed_in', me: { id: 'u1', roles: ['admin'] } as never })
    await flushPromises()
    expect(wrapper.get('[data-test="order-actions"] [data-test="staff-chat-open"]').text()).toContain('Message the customer')
    expect(wrapper.get('[data-test="order-status"]').text()).toBe('New')
    expect(wrapper.get('[data-test="order-phone"]').attributes('href')).toBe('tel:+998901234567')
    expect(wrapper.get('[data-test="order-map"]').attributes('href')).toContain('mlat=40.7821&mlon=72.3442')
    expect(wrapper.findAll('[data-test="item-qty"]').map((cell) => cell.text())).toEqual(['1,5 kg', '2'])
    expect(wrapper.get('[data-test="order-note"]').text()).toContain('Ring twice')
    const events = wrapper.findAll('[data-test="timeline-event"]')
    expect(events.map((item) => item.get('[data-test="timeline-label"]').text())).toEqual(['Start picking', 'Order placed'])
    expect(events[0]?.get('[data-test="timeline-move"]').text()).toBe('New → Picking')
    expect(events[0]?.get('[data-test="timeline-actor"]').text()).toBe('Zara')
    expect(events[0]?.get('[data-test="timeline-note"]').text()).toBe('Started early')
    const history = wrapper.get('[data-test="order-history"]')
    expect((history.element as HTMLDetailsElement).open).toBe(false)
    expect(wrapper.get('[data-test="order-history-toggle"]').text()).toContain('History (2)')
    expect(wrapper.get('[data-test="order-history-last"]').text()).toContain('Start picking')
  })

  it('shows only the allowed events as buttons', async () => {
    stubApi()
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    const buttons = wrapper.findAll('[data-test^="order-event-"]').map((button) => button.attributes('data-test'))
    expect(buttons).toEqual(['order-event-start_picking', 'order-event-cancel'])
    expect(wrapper.find('[data-test="order-event-pack"]').exists()).toBe(false)
  })

  it('posts an event without a reason and shows the refreshed status', async () => {
    const fetchFn = stubApi((url, init) => {
      if (init?.method === 'POST') return json(detail({ status: 'picking', allowed_events: ['pack', 'ask_customer', 'cancel'] }))
      return undefined
    })
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    await wrapper.get('[data-test="order-event-start_picking"]').trigger('click')
    await flushPromises()
    expect(posts(fetchFn)).toEqual([['/api/admin/orders/o1/events', { event: 'start_picking' }]])
    expect(wrapper.get('[data-test="order-status"]').text()).toBe('Picking')
    expect(wrapper.find('[data-test="order-event-pack"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="order-action-done"]').exists()).toBe(true)
  })

  it('cancel opens a panel and needs a reason before confirming', async () => {
    const fetchFn = stubApi((url, init) => (init?.method === 'POST' ? json(detail({ status: 'cancelled', allowed_events: [] })) : undefined))
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    await wrapper.get('[data-test="order-event-cancel"]').trigger('click')
    expect(posts(fetchFn)).toEqual([])
    expect(wrapper.find('[data-test="order-panel"]').exists()).toBe(true)
    await wrapper.get('[data-test="panel-reason"]').setValue('no')
    expect(wrapper.get('[data-test="panel-confirm"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="panel-reason"]').setValue('Customer called to cancel')
    await wrapper.get('[data-test="panel-confirm"]').trigger('submit')
    await flushPromises()
    expect(posts(fetchFn)).toEqual([['/api/admin/orders/o1/events', { event: 'cancel', reason: 'Customer called to cancel' }]])
    expect(wrapper.get('[data-test="order-status"]').text()).toBe('Cancelled')
    expect(wrapper.find('[data-test="order-panel"]').exists()).toBe(false)
  })

  it('override sends status and reason', async () => {
    const fetchFn = stubApi((url, init) => (init?.method === 'POST' ? json(detail({ status: 'delivered', allowed_events: [] })) : undefined))
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    await wrapper.get('[data-test="order-override"]').trigger('click')
    const options = wrapper.findAll('[data-test="override-status"] option').map((option) => option.attributes('value'))
    expect(options).not.toContain('confirmed')
    await wrapper.get('[data-test="override-status"]').setValue('delivered')
    await wrapper.get('[data-test="panel-reason"]').setValue('Courier forgot to tap')
    await wrapper.get('[data-test="panel-confirm"]').trigger('submit')
    await flushPromises()
    expect(posts(fetchFn)).toEqual([['/api/admin/orders/o1/override', { to_status: 'delivered', reason: 'Courier forgot to tap' }]])
    expect(wrapper.get('[data-test="order-status"]').text()).toBe('Delivered')
  })

  it('a failed action shows the translated error, keeps the panel and refreshes the order', async () => {
    let gets = 0
    const fetchFn = stubApi((url, init) => {
      if (init?.method === 'POST') return json({ code: 'order.illegal_transition', message: 'x', fields: { from: 'packed', event: 'cancel' } }, 409)
      if (url === '/api/admin/orders/o1') {
        gets += 1
        return json(gets === 1 ? detail() : detail({ status: 'packed', allowed_events: ['dispatch', 'cancel'] }))
      }
      return undefined
    })
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    await wrapper.get('[data-test="order-event-cancel"]').trigger('click')
    await wrapper.get('[data-test="panel-reason"]').setValue('Customer called to cancel')
    await wrapper.get('[data-test="panel-confirm"]').trigger('submit')
    await flushPromises()
    expect(posts(fetchFn)).toHaveLength(1)
    expect(wrapper.get('[data-test="order-action-error"]').text()).toBe('This action is not possible in the current status. The order was refreshed.')
    expect(wrapper.get('[data-test="order-status"]').text()).toBe('Packed')
    expect(wrapper.find('[data-test="order-panel"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="order-action-done"]').exists()).toBe(false)
  })

  it('translates the forbidden and reason codes', async () => {
    stubApi((url, init) => (init?.method === 'POST' ? fail('order.transition_forbidden', 403) : undefined))
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    await wrapper.get('[data-test="order-event-start_picking"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="order-action-error"]').text()).toBe('Your role cannot do this action.')
    expect(messages.uz.errors.order.reason_required).toBeTruthy()
    expect(messages.ru.errors.order.reason_required).toBeTruthy()
  })

  it('shows not found for a missing order', async () => {
    stubApi((url) => (url === '/api/admin/orders/zz' ? fail('order.not_found', 404) : undefined))
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/zz')
    expect(wrapper.get('[data-test="order-error"]').text()).toContain('Order not found.')
  })
})

describe('admin order fixes', () => {
  it('measures the reason after collapsing whitespace like the backend', () => {
    const cases: [string, boolean][] = [
      ['a      b', false],
      ['  abcd  ', false],
      ['ab   cde', true],
      ['abcde', true],
      [`${'a '.repeat(250)}`, true],
      ['a'.repeat(501), false]
    ]
    for (const [reason, valid] of cases) expect([reason, reasonValid(reason)]).toEqual([reason, valid])
  })

  it('today preset follows the clock across Tashkent midnight', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-11-19T18:30:00Z'))
    const fetchFn = stubApi()
    setActivePinia(createPinia())
    const store = useAdminOrdersStore()
    await store.setPreset('today')
    vi.setSystemTime(new Date('2026-11-19T19:30:00Z'))
    await store.load()
    const ranges = listCalls(fetchFn).map((url) => {
      const params = new URLSearchParams(url.split('?')[1])
      return [params.get('from'), params.get('to')]
    })
    expect(ranges).toEqual([['2026-11-19', '2026-11-19'], ['2026-11-20', '2026-11-20']])
  })

  it('only the pending event button spins; the others are disabled', async () => {
    let release: (response: Response) => void = () => undefined
    const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') return new Promise<Response>((resolve) => { release = resolve })
      if (url === '/api/admin/orders/o1') return json(detail())
      return fail('internal', 500)
    })
    vi.stubGlobal('fetch', fetchFn)
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    await wrapper.get('[data-test="order-event-start_picking"]').trigger('click')
    await flushPromises()
    const picking = wrapper.get('[data-test="order-event-start_picking"]')
    const cancel = wrapper.get('[data-test="order-event-cancel"]')
    expect(picking.attributes('aria-busy')).toBe('true')
    expect(cancel.attributes('aria-busy')).toBeUndefined()
    expect(cancel.attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="order-override"]').attributes('disabled')).toBeDefined()
    release(json(detail({ status: 'picking', allowed_events: ['pack', 'cancel'] })))
    await flushPromises()
    expect(wrapper.get('[data-test="order-event-cancel"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(false)
  })

  it('an address with only empty fields shows no address, and no map link without coordinates', async () => {
    const empty = { lat: null, lng: null, landmark: null, street: null, house: null, phone: null, label: null }
    stubApi((url) => (url === '/api/admin/orders/o1' ? json(detail({ address: empty })) : undefined))
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    expect(wrapper.get('[data-test="order-address"]').text()).toContain('No address')
    expect(wrapper.find('[data-test="order-map"]').exists()).toBe(false)
  })

  it('an address with a landmark but no coordinates hides the map link', async () => {
    const partial = { lat: null, lng: null, landmark: 'Near the bazaar', street: null, house: null, phone: null, label: null }
    stubApi((url) => (url === '/api/admin/orders/o1' ? json(detail({ address: partial })) : undefined))
    const { wrapper } = await mountPage(OrderPage, '/admin/orders/o1')
    expect(wrapper.get('[data-test="order-address"]').text()).toContain('Near the bazaar')
    expect(wrapper.find('[data-test="order-map"]').exists()).toBe(false)
  })
})
