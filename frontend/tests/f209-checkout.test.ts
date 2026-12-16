// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import CheckoutPage from '../src/ui/customer/orders/CheckoutPage.vue'
import OrderPage from '../src/ui/customer/orders/OrderPage.vue'
import OrdersPage from '../src/ui/customer/orders/OrdersPage.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import type { CartView } from '../src/core/api/cart'
import type { CheckoutOptions, Order } from '../src/core/api/orders'
import { defaultForm, placePayload, paymentMethodsOf } from '../src/core/domain/orders'
import { canCheckout } from '../src/core/domain/delivery'
import { useSessionStore } from '../src/core/stores/session'
import { useCheckoutStore } from '../src/core/stores/checkout'
import { fakeWebApp } from './telegramFake'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const customer = { id: 'u1', store_id: 's1', username: null, phone: '+998901234567', roles: ['customer'], locale: 'uz' }
const address = { id: 'a1', label: 'home', lat: '40.1', lng: '72.1', landmark: 'Eski bozor yonida', street: null, house: null, phone: '+998901234567', is_default: true }
const cartView: CartView = {
  lines: [{ product_id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, qty: '5.000', line_total: 60000, availability: 'in', flag: null, photo: null }],
  count: 1,
  subtotal: 60000,
  unavailable_count: 0
}
const quote = { deliverable: true, address_id: 'a1', subtotal: 60000, code: null, zone: { id: 'z1', name: 'Markaz' }, fee: 8000, free_from: null, free: false, distance_km: '1.00', total: 68000 }

function options(overrides: Partial<CheckoutOptions> = {}): CheckoutOptions {
  return { payment_methods: ['cash', 'transfer'], transfer_card: null, min_total: 30000, ordering_enabled: true, substitution_policies: ['call_me', 'best_match', 'no_substitute'], default_address: { id: 'a1', landmark: 'Eski bozor yonida', phone: '+998901234567', label: 'home' }, ...overrides }
}

function order(overrides: Partial<Order> = {}): Order {
  return {
    id: 'o1', number: 1001, status: 'confirmed', placed_at: '2026-11-19T07:30:00Z', substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
    address: { lat: '40.1', lng: '72.1', landmark: 'Eski bozor yonida', street: null, house: null, phone: '+998901234567', label: 'home' },
    delivery_zone_name: 'Markaz', subtotal: 60000, delivery_fee: 8000, total: 68000, note: null,
    items: [{ product_id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', requested_qty: '5.000', unit_price: 12000, line_total: 60000, status: 'pending' }],
    ...overrides
  }
}

interface Call { url: string; method: string; body: Record<string, unknown> | null }

function backend(place: (body: Record<string, unknown>, attempt: number) => Response, opts: CheckoutOptions = options()) {
  const calls: Call[] = []
  let attempt = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null
    calls.push({ url, method, body })
    if (url === '/api/checkout/options') return json(opts)
    if (url === '/api/me/addresses') return json({ items: [address] })
    if (url.startsWith('/api/cart/delivery')) return json(quote)
    if (url.startsWith('/api/cart')) return json(cartView)
    if (url === '/api/orders' && method === 'POST' && body) return place(body, ++attempt)
    if (url === '/api/orders') return json({ items: [order(), order({ id: 'o2', number: 1002, status: 'delivered' })], next_cursor: null })
    if (url === '/api/orders/o1') return json(order({ payment_method: 'transfer' }))
    return json({ code: 'not_found', message: 'x', fields: null }, 404)
  }))
  return calls
}

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }

async function mountAt(path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.$patch({ status: 'signed_in', me: customer })
  const { useCartStore } = await import('../src/core/stores/cart')
  await useCartStore().syncOwner('u1')
  const blank = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/checkout', name: 'customer-checkout', component: CheckoutPage },
      { path: '/orders', name: 'customer-orders', component: OrdersPage },
      { path: '/orders/:id', name: 'customer-order', component: OrderPage },
      { path: '/cart', name: 'customer-cart', component: blank },
      { path: '/', name: 'customer-home', component: blank },
      { path: '/account/addresses', name: 'customer-addresses', component: blank },
      { path: '/account/addresses/new', name: 'customer-address-new', component: blank }
    ]
  })
  await router.push(path)
  const i18n = createI18n({ legacy: false, locale: 'uz', fallbackLocale, messages })
  const wrapper = mount({ template: '<router-view />' }, { global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs } })
  await flushPromises()
  return { wrapper, router }
}

afterEach(() => {
  vi.unstubAllGlobals()
  delete (window as { Telegram?: unknown }).Telegram
})

describe('checkout domain', () => {
  it('opens checkout from the cart once the cart is ready and deliverable', () => {
    expect(canCheckout(true, { deliverable: true }, true)).toBe(true)
    expect(canCheckout(true, { deliverable: false }, true)).toBe(false)
  })

  it('builds the payload with defaults, trims the note and offers transfer only with a card', () => {
    const form = { ...defaultForm(), addressId: 'a1', note: '  ' }
    expect(placePayload(form, 'c1', 68000)).toEqual({ client_id: 'c1', address_id: 'a1', substitution_policy: 'call_me', payment_method: 'cash', expected_total: 68000 })
    expect(placePayload({ ...form, addressId: null }, 'c1', null)).toBeNull()
    expect(paymentMethodsOf(options())).toEqual(['cash'])
    expect(paymentMethodsOf(options({ transfer_card: '8600 **** 1234 Ali' }))).toEqual(['cash', 'transfer'])
  })
})

describe('checkout page', () => {
  it('shows address, substitution and payment choices with fee and total, and places the order', async () => {
    const calls = backend(() => json(order(), 201))
    const { wrapper, router } = await mountAt('/checkout')
    expect(wrapper.get('[data-test="checkout-address-line"]').text()).toBe('Eski bozor yonida · +998901234567')
    expect((wrapper.get('[data-test="policy-call_me"] input').element as HTMLInputElement).checked).toBe(true)
    expect(wrapper.get('[data-test="policy-best_match"]').text()).toContain('Oʻxshashi')
    expect(wrapper.get('[data-test="policy-no_substitute"]').text()).toContain('Kerak emas')
    expect(wrapper.get('[data-test="payment-cash"]').text()).toContain('Naqd pul')
    expect(wrapper.find('[data-test="payment-transfer"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="checkout-fee"]').text()).toContain('8 000 soʻm')
    expect(wrapper.get('[data-test="checkout-total"]').text()).toContain('68 000 soʻm')
    expect(wrapper.get('[data-test="checkout-place"]').text()).toBe('Buyurtma berish · 68 000 soʻm')
    await wrapper.get('[data-test="policy-best_match"] input').setValue(true)
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    const post = calls.find((call) => call.method === 'POST')
    expect(post?.body).toMatchObject({ address_id: 'a1', substitution_policy: 'best_match', payment_method: 'cash', expected_total: 68000 })
    expect(router.currentRoute.value.fullPath).toBe('/orders/o1')
    expect(calls.filter((call) => call.url.startsWith('/api/cart') && !call.url.includes('delivery') && call.method === 'GET').length).toBeGreaterThan(1)
    expect(wrapper.find('[data-test="order-placed"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="tracking-sentence"]').text()).toBe('Buyurtmangiz qabul qilindi. Tez orada yigʻishni boshlaymiz.')
    expect(wrapper.get('[data-test="order-number"]').text()).toBe('Buyurtma №1001')
    expect(wrapper.get('[data-test="tracking-now-label"]').text()).toBe('Qabul qilindi')
  })

  it('keeps the three substitution choices as rows of one card, each with its title and one-line description', async () => {
    backend(() => json(order(), 201))
    const { wrapper } = await mountAt('/checkout')
    const cards = wrapper.findAll('[data-test="checkout-substitution-card"]')
    expect(cards).toHaveLength(1)
    const rows = cards[0]!.findAll('label')
    expect(rows.map((row) => row.attributes('data-test'))).toEqual(['policy-call_me', 'policy-best_match', 'policy-no_substitute'])
    expect(rows.map((row) => row.find('.checkout__radio-title').text())).toEqual(['Soʻrang', 'Oʻxshashi', 'Kerak emas'])
    expect(rows.map((row) => row.find('.checkout__radio-hint').text())).toEqual(['Qoʻngʻiroq qilib soʻraymiz.', 'Oʻxshash mahsulot bilan almashtiramiz.', 'Bu mahsulotsiz yetkazamiz.'])
    expect(cards[0]!.findAll('input[type="radio"][name="substitution"]')).toHaveLength(3)
  })

  it('shows a single payment method as one plain line without a radio and still orders with it', async () => {
    const calls = backend(() => json(order(), 201))
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.get('[data-test="payment-only"]').text()).toBe('Naqd pul — Kuryerga naqd toʻlaysiz.')
    expect(wrapper.find('[data-test="checkout-payment"] input').exists()).toBe(false)
    expect(wrapper.find('[data-test="checkout-payment-card"]').exists()).toBe(false)
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toMatchObject({ payment_method: 'cash' })
  })

  it('keeps the selectable list in one card when two payment methods are available', async () => {
    const calls = backend(() => json(order(), 201), options({ transfer_card: '8600 **** 1234 Ali' }))
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.find('[data-test="payment-only"]').exists()).toBe(false)
    const card = wrapper.get('[data-test="checkout-payment-card"]')
    expect(card.findAll('label').map((row) => row.attributes('data-test'))).toEqual(['payment-cash', 'payment-transfer'])
    expect((card.get('[data-test="payment-input-cash"]').element as HTMLInputElement).checked).toBe(true)
    await card.get('[data-test="payment-input-transfer"]').setValue(true)
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toMatchObject({ payment_method: 'transfer' })
  })

  it('shows the totals once in the page flow, before the order bar that closes the page', async () => {
    backend(() => json(order(), 201))
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.findAll('[data-test="checkout-total"]')).toHaveLength(1)
    expect(wrapper.findAll('[data-test="checkout-subtotal"]')).toHaveLength(1)
    expect(wrapper.findAll('[data-test="checkout-fee"]')).toHaveLength(1)
    const totals = wrapper.get('[data-test="checkout-totals"]').element
    const bar = wrapper.get('[data-test="checkout-bar"]').element
    expect(totals.compareDocumentPosition(bar) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(bar.nextElementSibling).toBeNull()
    expect(bar.textContent).not.toContain('Jami')
  })

  it('shows the order status once, in the tracking row, without a separate pill', async () => {
    backend(() => json(order(), 201))
    const { wrapper } = await mountAt('/orders/o1')
    expect(wrapper.find('[data-test="order-status"]').exists()).toBe(false)
    expect(wrapper.find('.status-pill').exists()).toBe(false)
    expect(wrapper.get('[data-test="tracking-now-label"]').text()).toBe('Qabul qilindi')
  })

  it('shows the transfer option with the card text when a card is set', async () => {
    backend(() => json(order(), 201), options({ transfer_card: '8600 **** 1234 Ali' }))
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.get('[data-test="payment-transfer"]').text()).toContain('8600 **** 1234 Ali')
  })

  it('shows the minimum amount when below minimum and keeps the client id for the retry', async () => {
    const calls = backend((_, attempt) => (attempt === 1 ? json({ code: 'order.below_minimum', message: 'x', fields: { min_total: '100000' } }, 422) : json(order(), 201)))
    const { wrapper, router } = await mountAt('/checkout')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="checkout-error-text"]').text()).toBe('Eng kam buyurtma: 100 000 soʻm')
    expect(router.currentRoute.value.fullPath).toBe('/checkout')
    expect(wrapper.get('[data-test="checkout-place"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    const posts = calls.filter((call) => call.method === 'POST')
    expect(posts).toHaveLength(2)
    expect(posts[0]?.body?.client_id).toBe(posts[1]?.body?.client_id)
    expect(useCheckoutStore().clientId).toBeNull()
  })

  it('sends the customer back to the cart with unavailable lines highlighted', async () => {
    backend(() => json({ code: 'order.insufficient_stock', message: 'x', fields: { p1: 'insufficient' } }, 409))
    const { wrapper, router } = await mountAt('/checkout')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="checkout-error-text"]').text()).toBe('Baʼzi mahsulotlar yetarli emas. Savatni tekshiring.')
    expect(useCheckoutStore().problemLines).toEqual(['p1'])
    await wrapper.get('[data-test="checkout-back-to-cart"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/cart')
  })

  it('offers a change of address when outside zones and shows the impersonation refusal', async () => {
    backend((_, attempt) => (attempt === 1 ? json({ code: 'order.outside_zones', message: 'x', fields: null }, 422) : json({ code: 'order.impersonation_blocked', message: 'x', fields: null }, 403)))
    const { wrapper } = await mountAt('/checkout')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="checkout-error-address"]').text()).toBe('Manzilni oʻzgartirish')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="checkout-error-text"]').text()).toBe('Boshqa foydalanuvchi nomidan buyurtma berib boʻlmaydi.')
  })

  it('shows new totals when the total changed and resubmits with the confirmed total', async () => {
    const calls = backend((_, attempt) => (attempt === 1 ? json({ code: 'order.total_changed', message: 'x', fields: { subtotal: '64000', delivery_fee: '8000', total: '72000' } }, 409) : json(order({ total: 72000 }), 201)))
    const { wrapper, router } = await mountAt('/checkout')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="checkout-error-text"]').text()).toBe('Narxlar oʻzgardi. Yangi jami: 72 000 soʻm')
    expect(wrapper.get('[data-test="checkout-total"]').text()).toContain('72 000 soʻm')
    await wrapper.get('[data-test="checkout-confirm-total"]').trigger('click')
    await flushPromises()
    const posts = calls.filter((call) => call.method === 'POST')
    expect(posts[1]?.body?.expected_total).toBe(72000)
    expect(posts[1]?.body?.client_id).toBe(posts[0]?.body?.client_id)
    expect(router.currentRoute.value.fullPath).toBe('/orders/o1')
  })

  it('uses the Telegram MainButton to place the order', async () => {
    backend(() => json(order(), 201))
    const main = { setText: vi.fn(), show: vi.fn(), hide: vi.fn(), enable: vi.fn(), disable: vi.fn(), onClick: vi.fn(), offClick: vi.fn() }
    fakeWebApp({ MainButton: main })
    const { wrapper, router } = await mountAt('/checkout')
    expect(wrapper.find('[data-test="checkout-place"]').exists()).toBe(false)
    expect(main.setText).toHaveBeenLastCalledWith('Buyurtma berish · 68 000 soʻm')
    const handler = main.onClick.mock.calls[0]?.[0] as () => void
    handler()
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/orders/o1')
  })
})

describe('orders pages', () => {
  it('lists orders with number, Tashkent date, total and status word', async () => {
    backend(() => json(order(), 201))
    const { wrapper } = await mountAt('/orders')
    const rows = wrapper.findAll('[data-test="orders-row"]')
    expect(rows).toHaveLength(2)
    expect(rows[0]?.text()).toContain('Buyurtma №1001')
    expect(rows[0]?.text()).toContain('68 000 soʻm')
    expect(rows[0]?.get('[data-test="orders-date"]').text()).toContain('12:30')
    expect(rows[1]?.get('[data-test="orders-status"]').text()).toBe('Yetkazildi')
  })

  it('shows transfer instructions on an order paid by transfer', async () => {
    backend(() => json(order(), 201), options({ transfer_card: '8600 **** 1234 Ali' }))
    const { wrapper } = await mountAt('/orders/o1')
    expect(wrapper.get('[data-test="order-transfer"]').text()).toContain('8600 **** 1234 Ali')
    expect(wrapper.get('[data-test="order-total"]').text()).toContain('68 000 soʻm')
  })
})

describe('checkout should-fixes', () => {
  it('shows the paused notice and disables placing when online ordering is off', async () => {
    const calls = backend(() => json(order(), 201), options({ ordering_enabled: false }))
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.get('[data-test="checkout-paused"]').text()).toBe('Onlayn buyurtma vaqtincha toʻxtatilgan. Keyinroq urinib koʻring.')
    expect(wrapper.get('[data-test="checkout-place"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(calls.filter((call) => call.method === 'POST')).toHaveLength(0)
    expect(canCheckout(true, { deliverable: true }, false)).toBe(false)
  })

  it('translates a paused refusal from the server and keeps the customer on checkout', async () => {
    backend(() => json({ code: 'order.ordering_paused', message: 'x', fields: null }, 503))
    const { wrapper, router } = await mountAt('/checkout')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="checkout-error-text"]').text()).toBe('Onlayn buyurtma vaqtincha toʻxtatilgan.')
    expect(router.currentRoute.value.fullPath).toBe('/checkout')
  })

  it('shows the minimum total and disables placing while the subtotal is below it', async () => {
    const calls = backend(() => json(order(), 201), options({ min_total: 100000 }))
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.get('[data-test="checkout-min-total"]').text()).toBe('Eng kam buyurtma: 100 000 soʻm')
    expect(wrapper.get('[data-test="checkout-place"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(calls.filter((call) => call.method === 'POST')).toHaveLength(0)
  })

  it('enables placing when the subtotal reaches the minimum', async () => {
    backend(() => json(order(), 201), options({ min_total: 60000 }))
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.get('[data-test="checkout-min-total"]').text()).toBe('Eng kam buyurtma: 60 000 soʻm')
    expect(wrapper.get('[data-test="checkout-place"]').attributes('disabled')).toBeUndefined()
  })

  it('clears highlighted lines and starts a new attempt when the cart changes after a failure', async () => {
    const calls = backend((_, attempt) => (attempt === 1 ? json({ code: 'order.insufficient_stock', message: 'x', fields: { p1: 'insufficient' } }, 409) : json(order({ items: [{ ...order().items[0]!, requested_qty: '3.000' }] }), 201)))
    const { wrapper } = await mountAt('/checkout')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    const checkout = useCheckoutStore()
    expect(checkout.problemLines).toEqual(['p1'])
    const { useCartStore } = await import('../src/core/stores/cart')
    useCartStore().server = { ...cartView, lines: cartView.lines.map((line) => ({ ...line, qty: '3.000' })) }
    await flushPromises()
    expect(checkout.problemLines).toEqual([])
    expect(checkout.clientId).toBeNull()
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    const posts = calls.filter((call) => call.method === 'POST')
    expect(posts).toHaveLength(2)
    expect(posts[0]?.body?.client_id).not.toBe(posts[1]?.body?.client_id)
  })

  it('clears highlighted lines when the problem line is removed', async () => {
    backend(() => json({ code: 'order.insufficient_stock', message: 'x', fields: { p1: 'insufficient' } }, 409))
    await mountAt('/checkout')
    const checkout = useCheckoutStore()
    await checkout.place(68000)
    expect(checkout.problemLines).toEqual(['p1'])
    const { useCartStore } = await import('../src/core/stores/cart')
    useCartStore().server = { ...cartView, lines: [], count: 0, subtotal: 0 }
    await flushPromises()
    expect(checkout.problemLines).toEqual([])
  })

  it('starts a new attempt when a replay returns an order with other items than the cart', async () => {
    const stale = order({ id: 'o9', number: 999, items: [{ ...order().items[0]!, product_id: 'p9' }] })
    const calls = backend((_, attempt) => (attempt === 1 ? json({ code: 'server_error', message: 'x', fields: null }, 500) : attempt === 2 ? json(stale, 200) : json(order(), 201)))
    const { wrapper, router } = await mountAt('/checkout')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    const posts = calls.filter((call) => call.method === 'POST')
    expect(posts).toHaveLength(3)
    expect(posts[1]?.body?.client_id).toBe(posts[0]?.body?.client_id)
    expect(posts[2]?.body?.client_id).not.toBe(posts[1]?.body?.client_id)
    expect(router.currentRoute.value.fullPath).toBe('/orders/o1')
  })
})

describe('orders list paging and order refresh', () => {
  function withList(pages: Record<string, Response | (() => Response)>) {
    const base = vi.mocked(fetch)
    const inner = base.getMockImplementation()!
    vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
      const page = pages[url]
      if (page) return typeof page === 'function' ? page() : page.clone()
      return inner(url, init)
    }))
  }

  it('loads more orders with the next cursor and hides the button at the end', async () => {
    backend(() => json(order(), 201))
    withList({
      '/api/orders': json({ items: [order()], next_cursor: 'o1' }),
      '/api/orders?cursor=o1': json({ items: [order({ id: 'o2', number: 1002, status: 'delivered' })], next_cursor: null })
    })
    const { wrapper } = await mountAt('/orders')
    expect(wrapper.findAll('[data-test="orders-row"]')).toHaveLength(1)
    await wrapper.get('[data-test="orders-more"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="orders-row"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="orders-more"]').exists()).toBe(false)
  })

  it('keeps the list and shows an error when loading more fails', async () => {
    backend(() => json(order(), 201))
    withList({
      '/api/orders': json({ items: [order()], next_cursor: 'o1' }),
      '/api/orders?cursor=o1': () => json({ code: 'server_error', message: 'x', fields: null }, 500)
    })
    const { wrapper } = await mountAt('/orders')
    await wrapper.get('[data-test="orders-more"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="orders-row"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="orders-more-error"]').text()).toBe('Yuklab boʻlmadi. Qayta urinib koʻring.')
    expect(wrapper.find('[data-test="orders-more"]').exists()).toBe(true)
  })

  it('refetches the order on visit instead of showing a cached status', async () => {
    backend(() => json(order(), 201))
    withList({ '/api/orders/o1': () => json(order({ status: 'delivered' })) })
    const { wrapper } = await mountAt('/orders')
    const { useOrdersStore } = await import('../src/core/stores/orders')
    useOrdersStore().remember(order({ status: 'confirmed' }))
    await wrapper.get('[data-test="orders-row"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="tracking-now-label"]').text()).toContain('Yetkazildi')
  })
})

describe('compact orders rows', () => {
  it('keeps the reorder control an icon-only button outside the row link, named by the existing words', async () => {
    backend(() => json(order(), 201))
    const { wrapper, router } = await mountAt('/orders')
    const item = wrapper.get('[data-test="orders-list"] li')
    const row = item.get('[data-test="orders-row"]')
    expect(row.attributes('href')).toBe('/orders/o1')
    expect(row.find('[data-test="reorder-button"]').exists()).toBe(false)
    const button = item.get('[data-test="reorder-button"]')
    expect(button.attributes('aria-label')).toBe('Qayta buyurtma berish')
    expect(button.text()).toBe('')
    await button.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/orders')
  })
})
