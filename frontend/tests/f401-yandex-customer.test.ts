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


import { useSessionStore } from '../src/core/stores/session'
import { useCheckoutStore } from '../src/core/stores/checkout'
import { prepaymentRequired } from '../src/core/domain/yandex'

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
let quote: Record<string, unknown> = {}
const baseQuote = { deliverable: true, address_id: 'a1', subtotal: 60000, code: null, zone: { id: 'z1', name: 'Markaz' }, fee: 8000, free_from: null, free: false, distance_km: '1.00', total: 68000 }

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
    if (url === '/api/orders/o1') return json(customerOrder)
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

let customerOrder: Order = order()
const card = options({ transfer_card: '8600 **** 1234 Ali' })

describe('checkout with Yandex prepayment', () => {
  it('reads requires_prepayment only from a deliverable quote', () => {
    expect(prepaymentRequired({ ...baseQuote, requires_prepayment: true } as never)).toBe(true)
    expect(prepaymentRequired({ ...baseQuote, requires_prepayment: false } as never)).toBe(false)
    expect(prepaymentRequired(null)).toBe(false)
  })

  it('preselects transfer, disables cash with an explanation and places with transfer', async () => {
    quote = { ...baseQuote, requires_prepayment: true }
    const calls = backend(() => json(order({ payment_method: 'transfer' }), 201), card)
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.get('[data-test="checkout-prepayment"]').text()).toContain('oldindan oʻtkazma')
    const cash = wrapper.get('[data-test="payment-input-cash"]').element as HTMLInputElement
    expect(cash.disabled).toBe(true)
    expect(wrapper.get('[data-test="payment-cash-disabled"]').text()).toBe('Bu manzil uchun mavjud emas')
    expect((wrapper.get('[data-test="payment-input-transfer"]').element as HTMLInputElement).checked).toBe(true)
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toMatchObject({ payment_method: 'transfer' })
  })

  it('keeps cash available when the zone does not need prepayment', async () => {
    quote = { ...baseQuote, requires_prepayment: false }
    backend(() => json(order(), 201), card)
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.find('[data-test="checkout-prepayment"]').exists()).toBe(false)
    expect((wrapper.get('[data-test="payment-input-cash"]').element as HTMLInputElement).disabled).toBe(false)
    expect((wrapper.get('[data-test="payment-input-cash"]').element as HTMLInputElement).checked).toBe(true)
  })

  it('maps 422 order.prepayment_required to a message and switches to transfer', async () => {
    quote = { ...baseQuote, requires_prepayment: false }
    const calls = backend((_, attempt) => (attempt === 1 ? json({ code: 'order.prepayment_required', message: 'x', fields: { payment_method: 'prepayment_required' } }, 422) : json(order({ payment_method: 'transfer' }), 201)), card)
    const { wrapper } = await mountAt('/checkout')
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Bu manzil uchun naqd toʻlov yoʻq. Oʻtkazmani tanlang.')
    expect((wrapper.get('[data-test="payment-input-cash"]').element as HTMLInputElement).disabled).toBe(true)
    expect((wrapper.get('[data-test="payment-input-transfer"]').element as HTMLInputElement).checked).toBe(true)
    expect(useCheckoutStore().form.payment).toBe('transfer')
    expect(calls.filter((call) => call.method === 'POST').length).toBe(1)
  })
})

describe('customer order page tracking link', () => {
  it('shows Kuzatish opening the Yandex link in a new tab', async () => {
    quote = baseQuote
    customerOrder = order({ status: 'out_for_delivery', delivery_provider: 'yandex', tracking_url: 'https://go.yandex/route/abc' })
    backend(() => json(order(), 201))
    const { wrapper } = await mountAt('/orders/o1')
    const link = wrapper.get('[data-test="order-yandex-track"]')
    expect(link.text()).toContain('Kuzatish')
    expect(link.attributes('href')).toBe('https://go.yandex/route/abc')
    expect(link.attributes('target')).toBe('_blank')
  })

  it('hides the link for own couriers', async () => {
    customerOrder = order({ status: 'out_for_delivery', delivery_provider: null, tracking_url: null })
    backend(() => json(order(), 201))
    const { wrapper } = await mountAt('/orders/o1')
    expect(wrapper.find('[data-test="order-yandex-track"]').exists()).toBe(false)
  })
})
