// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import CustomerLayout from '../src/ui/customer/CustomerLayout.vue'
import HomePage from '../src/ui/customer/HomePage.vue'
import OrderPage from '../src/ui/customer/orders/OrderPage.vue'
import OrdersPage from '../src/ui/customer/orders/OrdersPage.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import type { CartLine, CartView } from '../src/core/api/cart'
import type { FrequentItem, ReorderResult } from '../src/core/api/buyAgain'
import type { Order } from '../src/core/api/orders'
import { oneTapQty } from '../src/core/domain/buyAgain'
import { useBuyAgainStore } from '../src/core/stores/buyAgain'
import { useCartStore } from '../src/core/stores/cart'
import { useCheckoutStore } from '../src/core/stores/checkout'
import { useSessionStore } from '../src/core/stores/session'

const blank = { template: '<div />' }

function frequent(overrides: Partial<FrequentItem> = {}): FrequentItem {
  return { id: 'p1', name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, availability: 'in', photo: null, last_qty: '1.500', ...overrides }
}

function line(overrides: Partial<CartLine> = {}): CartLine {
  return { product_id: 'p1', name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, qty: '1.500', line_total: 18000, availability: 'in', photo: null, flag: null, ...overrides }
}

function view(lines: CartLine[]): CartView {
  return { lines, count: lines.length, subtotal: lines.reduce((sum, item) => sum + item.line_total, 0), unavailable_count: 0 }
}

function order(): Order {
  return {
    id: 'o1', number: 101, status: 'delivered', placed_at: '2026-11-19T05:30:00Z', timeline: [{ status: 'delivered', at: '2026-11-19T05:30:00Z', reason: null }], version: '1',
    substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'paid',
    address: { lat: '40.78', lng: '72.34', landmark: 'Bazaar', street: null, house: null, phone: '+998901234567', label: null },
    delivery_zone_name: null, subtotal: 10000, delivery_fee: 0, total: 10000, note: null, items: []
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function person(id: string, roles: string[]) {
  return { id, store_id: 's1', username: null, phone: '+998901234567', roles, locale: 'uz' }
}

interface Backend {
  me: ReturnType<typeof person> | null
  cart: CartView
  frequent: Record<string, FrequentItem[]>
  reorder: () => Response
  calls: { url: string; method: string; body: string | null }[]
}

function backend(): Backend {
  const state: Backend = {
    me: person('u1', ['customer']),
    cart: view([]),
    frequent: { u1: [frequent()] },
    reorder: () => json({ cart: view([line()]), added: [{ product_id: 'p1', qty: '1.500' }], skipped: [] }),
    calls: []
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    state.calls.push({ url, method, body: typeof init?.body === 'string' ? init.body : null })
    if (url === '/api/auth/me') return state.me ? json(state.me) : json({ code: 'auth.not_signed_in', message: 'x', fields: null }, 401)
    if (url === '/api/auth/logout') {
      state.me = null
      return json({})
    }
    if (url === '/api/cart') return json(state.cart)
    if (url.startsWith('/api/cart/items/')) {
      const qty = (JSON.parse(String(init?.body)) as { qty: string }).qty
      state.cart = view([line({ qty: Number(qty).toFixed(3) })])
      return json(state.cart)
    }
    if (url.startsWith('/api/catalog/frequent')) return json({ items: state.me ? state.frequent[state.me.id] ?? [] : [] })
    if (url === '/api/catalog/home') return json({ store: { name: 'Ali market' }, categories: [] })
    if (url === '/api/orders/o1/reorder' && method === 'POST') return state.reorder()
    if (url === '/api/orders/o1') return json(order())
    if (url.startsWith('/api/orders/o1/status')) return json({ status: 'delivered', version: '1', changed: false })
    if (url === '/api/orders') return json({ items: [order()], next_cursor: null })
    if (url === '/api/checkout/options') return json({ payment_methods: ['cash'], transfer_card: null, min_total: 0, ordering_enabled: true, substitution_policies: ['call_me'], default_address: null })
    if (url === '/api/addresses') return json({ items: [] })
    return json({ code: 'not_found', message: 'x', fields: null }, 404)
  }))
  return state
}

async function mountAt(path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/',
        component: CustomerLayout,
        children: [
          { path: '', name: 'customer-home', component: HomePage },
          { path: 'p/:id', name: 'customer-product', component: blank },
          { path: 'c/:id', name: 'customer-category', component: blank },
          { path: 'search', name: 'customer-search', component: blank },
          { path: 'cart', name: 'customer-cart', component: blank },
          { path: 'checkout', name: 'customer-checkout', component: blank },
          { path: 'orders', name: 'customer-orders', component: OrdersPage },
          { path: 'orders/:id', name: 'customer-order', component: OrderPage },
          { path: 'addresses', name: 'customer-addresses', component: blank },
          { path: 'addresses/new', name: 'customer-address-new', component: blank },
          { path: 'account', name: 'customer-account', component: blank },
          { path: 'account/sign-in', name: 'customer-sign-in', component: blank }
        ]
      }
    ]
  })
  await useSessionStore().loadMe()
  await router.push(path)
  const i18n = createI18n({ legacy: false, locale: 'uz', fallbackLocale, messages })
  const wrapper = mount({ template: '<router-view />' }, {
    global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs: { 'q-icon': true, 'q-spinner': true } }
  })
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('one-tap quantity', () => {
  it('uses the last quantity when it is step-aligned, otherwise one step', () => {
    const cases: [string | null, string, string][] = [
      ['1.500', '0.500', '1.500'],
      ['1.300', '0.500', '0.500'],
      ['0.250', '0.500', '0.500'],
      [null, '1', '1'],
      ['3', '1', '3'],
      ['abc', '1', '1']
    ]
    for (const [last, step, expected] of cases) expect(oneTapQty(last, step)).toBe(expected)
  })
})

describe('home buy-again row', () => {
  it('shows the signed-in customer’s frequent items with name, price and an all-orders link', async () => {
    backend()
    const { wrapper } = await mountAt('/')
    const row = wrapper.find('[data-test="buy-again"]')
    expect(row.exists()).toBe(true)
    expect(row.text()).toContain('Yana buyurtma')
    expect(wrapper.findAll('[data-test="buy-again-card"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="buy-again-name"]').text()).toBe('Olma')
    expect(row.text()).toContain('12 000')
    const all = wrapper.find('[data-test="buy-again-all"]')
    expect(all.text()).toBe('Hammasi')
    expect(all.attributes('href')).toBe('/orders')
  })

  it('is hidden for guests, staff and customers without past orders', async () => {
    const state = backend()
    state.me = null
    let mounted = await mountAt('/')
    expect(mounted.wrapper.find('[data-test="buy-again"]').exists()).toBe(false)
    expect(state.calls.some((call) => call.url.startsWith('/api/catalog/frequent'))).toBe(false)
    mounted.wrapper.unmount()

    state.me = person('s1', ['admin'])
    mounted = await mountAt('/')
    expect(mounted.wrapper.find('[data-test="buy-again"]').exists()).toBe(false)
    expect(state.calls.some((call) => call.url.startsWith('/api/catalog/frequent'))).toBe(false)
    mounted.wrapper.unmount()

    state.me = person('u2', ['customer'])
    mounted = await mountAt('/')
    expect(state.calls.some((call) => call.url.startsWith('/api/catalog/frequent'))).toBe(true)
    expect(mounted.wrapper.find('[data-test="buy-again"]').exists()).toBe(false)
  })

  it('adds the last quantity through the cart and then shows the stepper', async () => {
    const state = backend()
    const { wrapper } = await mountAt('/')
    await wrapper.find('[data-test="buy-again"] [data-test="add-to-cart"]').trigger('click')
    await flushPromises()
    expect(state.calls.filter((call) => call.method === 'PUT').map((call) => call.body)).toEqual([JSON.stringify({ qty: '1.5' })])
    expect(wrapper.find('[data-test="buy-again"] [data-test="cart-stepper"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="buy-again"] [data-test="add-to-cart"]').exists()).toBe(false)
  })

  it('drops user A’s items on sign-out and loads user B’s after sign-in', async () => {
    const state = backend()
    state.frequent.u2 = [frequent({ id: 'p7', name_uz: 'Non' })]
    const { wrapper } = await mountAt('/')
    expect(wrapper.find('[data-test="buy-again-name"]').text()).toBe('Olma')
    await useSessionStore().logout()
    await flushPromises()
    expect(wrapper.find('[data-test="buy-again"]').exists()).toBe(false)
    expect(useBuyAgainStore().items).toEqual([])
    state.me = person('u2', ['customer'])
    await useSessionStore().loadMe()
    await flushPromises()
    expect(wrapper.findAll('[data-test="buy-again-name"]').map((node) => node.text())).toEqual(['Non'])
  })
})

describe('reorder', () => {
  it('fills the cart from the order page and lists skipped items with reasons', async () => {
    const state = backend()
    const result: ReorderResult = {
      cart: view([line()]),
      added: [{ product_id: 'p1', qty: '1.500' }],
      skipped: [
        { product_id: 'p2', name_uz: 'Anor', name_ru: 'Гранат', reason: 'out_of_stock' },
        { product_id: 'p3', name_uz: 'Shaftoli', name_ru: 'Персик', reason: 'inactive' },
        { product_id: 'p4', name_uz: 'Uzum', name_ru: 'Виноград', reason: 'limit' }
      ]
    }
    state.reorder = () => json(result)
    const { wrapper } = await mountAt('/orders/o1')
    const button = wrapper.find('[data-test="reorder-button"]')
    expect(button.text()).toContain('Qayta buyurtma berish')
    await button.trigger('click')
    await flushPromises()
    const notice = wrapper.find('[data-test="reorder-notice"]')
    expect(notice.exists()).toBe(true)
    expect(wrapper.find('[data-test="reorder-summary"]').text()).toBe('Mahsulotlar savatga qoʻshildi.')
    expect(wrapper.findAll('[data-test="reorder-skipped"]').map((node) => node.text())).toEqual([
      'Anor — tugagan',
      'Shaftoli — sotuvda yoʻq',
      'Uzum — savat chegarasi'
    ])
    expect(wrapper.find('[data-test="reorder-cart-link"]').attributes('href')).toBe('/cart')
    expect(useCartStore().view.count).toBe(1)
  })

  it('reorders from the orders list', async () => {
    const state = backend()
    const { wrapper } = await mountAt('/orders')
    await wrapper.find('[data-test="reorder-button"]').trigger('click')
    await flushPromises()
    expect(state.calls.some((call) => call.url === '/api/orders/o1/reorder' && call.method === 'POST')).toBe(true)
    expect(wrapper.find('[data-test="reorder-summary"]').text()).toBe('Mahsulotlar savatga qoʻshildi.')
    expect(wrapper.find('[data-test="reorder-skipped"]').exists()).toBe(false)
  })

  it('shows a translated error, keeps the cart unchanged and re-enables the button', async () => {
    const state = backend()
    state.reorder = () => json({ code: 'order.not_found', message: 'x', fields: null }, 404)
    const { wrapper } = await mountAt('/orders/o1')
    await wrapper.find('[data-test="reorder-button"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="reorder-error"]').text()).toBe('Buyurtma topilmadi.')
    expect(wrapper.find('[data-test="reorder-notice"]').exists()).toBe(false)
    expect(useCartStore().view.count).toBe(0)
    expect(wrapper.find('[data-test="reorder-button"]').attributes('disabled')).toBeUndefined()
  })

  it('waits for a pending cart write before reordering', async () => {
    const state = backend()
    const { wrapper } = await mountAt('/')
    const order: string[] = []
    const fetchMock = vi.mocked(fetch)
    const original = fetchMock.getMockImplementation()
    let releasePut: () => void = () => undefined
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.startsWith('/api/cart/items/')) {
        order.push('put-start')
        await new Promise<void>((resolve) => { releasePut = resolve })
        order.push('put-end')
      }
      if (url === '/api/orders/o1/reorder') order.push('reorder')
      return original ? original(input, init) : json({})
    })
    await wrapper.find('[data-test="buy-again"] [data-test="add-to-cart"]').trigger('click')
    const reorder = useBuyAgainStore().reorder('o1')
    await flushPromises()
    expect(order).toEqual(['put-start'])
    releasePut()
    await reorder
    await flushPromises()
    expect(order).toEqual(['put-start', 'put-end', 'reorder'])
    expect(state.calls.filter((call) => call.url === '/api/orders/o1/reorder')).toHaveLength(1)
  })
})

describe('buy-again fixes', () => {
  it('labels out-of-stock cards with icon and word and shows the unit next to the price', async () => {
    const state = backend()
    state.frequent.u1 = [frequent(), frequent({ id: 'p2', name_uz: 'Non', unit: 'piece', step: '1.000', is_weighed: false, price: 4000, availability: 'out', last_qty: '2.000' })]
    const { wrapper } = await mountAt('/')
    const cards = wrapper.findAll('[data-test="buy-again-card"]')
    expect(cards[0]?.find('[data-test="buy-again-out"]').exists()).toBe(false)
    expect(cards[0]?.find('[data-test="product-price"]').text()).toBe('12 000 soʻm / kg')
    const out = cards[1]?.find('[data-test="buy-again-out"]')
    expect(out?.text()).toBe('Tugagan')
    expect(out?.find('q-icon-stub').exists()).toBe(true)
    expect(cards[1]?.find('[data-test="product-price"]').text()).toBe('4 000 soʻm')
  })

  it('reloads frequent items when the row mounts again and keeps the old items while loading', async () => {
    const state = backend()
    const { wrapper, router } = await mountAt('/')
    await router.push('/orders')
    await flushPromises()
    state.frequent.u1 = [frequent({ id: 'p9', name_uz: 'Sut' })]
    const before = state.calls.filter((call) => call.url.startsWith('/api/catalog/frequent')).length
    const pending = router.push('/')
    await Promise.resolve()
    await pending
    expect(useBuyAgainStore().state).toBe('loading')
    expect(wrapper.findAll('[data-test="buy-again-name"]').map((node) => node.text())).toEqual(['Olma'])
    await flushPromises()
    expect(state.calls.filter((call) => call.url.startsWith('/api/catalog/frequent')).length).toBe(before + 1)
    expect(wrapper.findAll('[data-test="buy-again-name"]').map((node) => node.text())).toEqual(['Sut'])
  })

  it('loads frequent items once on first mount', async () => {
    const state = backend()
    await mountAt('/')
    expect(state.calls.filter((call) => call.url.startsWith('/api/catalog/frequent'))).toHaveLength(1)
  })

  it('reloads frequent items after an order is placed', async () => {
    const state = backend()
    await mountAt('/orders')
    const before = state.calls.filter((call) => call.url.startsWith('/api/catalog/frequent')).length
    const checkout = useCheckoutStore()
    checkout.chooseAddress('a1')
    state.frequent.u1 = [frequent({ id: 'p9', name_uz: 'Sut' })]
    expect(await checkout.place(null)).not.toBeNull()
    await flushPromises()
    expect(state.calls.filter((call) => call.url.startsWith('/api/catalog/frequent')).length).toBe(before + 1)
    expect(useBuyAgainStore().items.map((item) => item.id)).toEqual(['p9'])
  })

  it('does not reload after a failed order', async () => {
    const state = backend()
    await mountAt('/orders')
    const before = state.calls.filter((call) => call.url.startsWith('/api/catalog/frequent')).length
    const checkout = useCheckoutStore()
    checkout.chooseAddress('a1')
    const failing = { place: () => Promise.reject(new Error('down')) } as unknown as Parameters<typeof checkout.place>[1]
    expect(await checkout.place(null, failing)).toBeNull()
    await flushPromises()
    expect(state.calls.filter((call) => call.url.startsWith('/api/catalog/frequent')).length).toBe(before)
    expect(useBuyAgainStore().items.map((item) => item.id)).toEqual(['p1'])
  })

  it('applies only the latest frequent response when two loads overlap', async () => {
    setActivePinia(createPinia())
    const store = useBuyAgainStore()
    store.owner = 'user:u1'
    let resolveFirst: (value: { items: FrequentItem[] }) => void = () => undefined
    const slow = { frequent: () => new Promise<{ items: FrequentItem[] }>((resolve) => { resolveFirst = resolve }), reorder: vi.fn() }
    const fast = { frequent: () => Promise.resolve({ items: [frequent({ id: 'p9' })] }), reorder: vi.fn() }
    const first = store.loadFrequent(slow)
    await store.loadFrequent(fast)
    resolveFirst({ items: [frequent({ id: 'old' })] })
    await first
    expect(store.items.map((item) => item.id)).toEqual(['p9'])
    expect(store.state).toBe('ready')
  })

  it('keeps an empty live region mounted and puts the notice inside it', async () => {
    backend()
    const { wrapper } = await mountAt('/orders/o1')
    const live = wrapper.find('[data-test="reorder-live"]')
    expect(live.attributes('role')).toBe('status')
    expect(live.find('[data-test="reorder-notice"]').exists()).toBe(false)
    await wrapper.find('[data-test="reorder-button"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="reorder-live"] [data-test="reorder-notice"]').exists()).toBe(true)
  })
})
