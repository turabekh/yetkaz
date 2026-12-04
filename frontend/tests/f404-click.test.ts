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
import DevClickSimulate from '../src/ui/admin/dev/DevClickSimulate.vue'
import { useClickPayStore } from '../src/core/stores/clickPay'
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

function options(overrides: Partial<CheckoutOptions> = {}): CheckoutOptions {
  return { payment_methods: ['cash', 'transfer', 'click'], transfer_card: null, click_available: true, min_total: 0, ordering_enabled: true, substitution_policies: ['call_me', 'best_match', 'no_substitute'], default_address: { id: 'a1', landmark: 'Eski bozor yonida', phone: '+998901234567', label: 'home' }, ...overrides }
}

function backend(opts: { place?: (body: Record<string, unknown>) => Response; options?: () => CheckoutOptions; link?: () => Response; detail?: Order; current?: () => Order; status?: () => Response } = {}) {
  const calls: Call[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : null
    calls.push({ url, method, body })
    if (url === '/api/checkout/options') return json((opts.options ?? options)())
    if (url === '/api/me/addresses') return json({ items: [address] })
    if (url.startsWith('/api/cart/delivery')) return json(quote)
    if (url.startsWith('/api/cart')) return json(cartView)
    if (url === '/api/orders' && method === 'POST' && body) return (opts.place ?? (() => json(order({ payment_method: 'click', amount_paid: 0, amount_due: 68000 }), 201)))(body)
    if (url === '/api/orders/o1/click-link') return (opts.link ?? (() => json({ url: 'https://my.click.uz/services/pay?amount=68000' })))()
    if (url === '/api/orders/o1') return json(opts.current?.() ?? opts.detail ?? order({ payment_method: 'click', amount_paid: 0, amount_due: 68000 }))
    if (url.startsWith('/api/orders/o1/status')) return opts.status?.() ?? json({ status: 'confirmed', version: '1', changed: false })
    if (url === '/api/admin/dev/click/simulate') return json({ prepare: { error: 0, error_note: 'Success' }, complete: { error: 0, error_note: 'Success' } })
    return json({ code: 'not_found', message: 'x', fields: null }, 404)
  }))
  return calls
}

describe('F-404 checkout with Click', () => {
  it('shows the Click row with its hint only when Click is available', async () => {
    backend()
    const { wrapper } = await mountAt('/checkout')
    expect(wrapper.get('[data-test="payment-click"]').text()).toContain('Click')
    expect(wrapper.get('[data-test="payment-click"]').text()).toContain('Click ilovasi orqali onlayn toʻlaysiz.')
    wrapper.unmount()
    backend({ options: () => options({ click_available: false, payment_methods: ['cash'] }) })
    const second = await mountAt('/checkout')
    expect(second.wrapper.find('[data-test="payment-click"]').exists()).toBe(false)
  })

  it('places a Click order, navigates to the order and opens the link in Telegram', async () => {
    const openLink = vi.fn()
    fakeWebApp({ openLink })
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    const calls = backend()
    const { wrapper, router } = await mountAt('/checkout')
    await wrapper.get('[data-test="payment-input-click"]').setValue(true)
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toMatchObject({ payment_method: 'click' })
    expect(router.currentRoute.value.fullPath).toBe('/orders/o1')
    expect(openLink).toHaveBeenCalledWith('https://my.click.uz/services/pay?amount=68000')
  })

  it('opens the link with location outside Telegram', async () => {
    backend()
    const opened: string[] = []
    const ok = await (async () => {
      setActivePinia(createPinia())
      const { ordersApi } = await import('../src/core/api/orders')
      return useClickPayStore().pay('o1', ordersApi(), (url) => opened.push(url))
    })()
    expect(ok).toBe(true)
    expect(opened).toEqual(['https://my.click.uz/services/pay?amount=68000'])
  })

  it('offers Click besides transfer on a Yandex-only address and keeps cash disabled', async () => {
    backend()
    const { wrapper } = await mountAt('/checkout')
    useCheckoutStore().requirePrepayment(true)
    await flushPromises()
    expect((wrapper.get('[data-test="payment-input-cash"]').element as HTMLInputElement).disabled).toBe(true)
    expect((wrapper.get('[data-test="payment-input-click"]').element as HTMLInputElement).disabled).toBe(false)
    expect(useCheckoutStore().form.payment).toBe('click')
  })

  it('refreshes options and shows a message when Click became unavailable', async () => {
    let available = true
    const calls = backend({
      options: () => options(available ? {} : { click_available: false, payment_methods: ['cash'] }),
      place: () => {
        available = false
        return json({ code: 'order.payment_invalid', message: 'x', fields: { payment_method: 'unavailable' } }, 422)
      }
    })
    const { wrapper, router } = await mountAt('/checkout')
    await wrapper.get('[data-test="payment-input-click"]').setValue(true)
    await wrapper.get('[data-test="checkout-place"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/checkout')
    expect(wrapper.get('[data-test="checkout-error-text"]').text()).toBe('Click hozir ishlamayapti. Boshqa toʻlov usulini tanlang.')
    expect(calls.filter((call) => call.url === '/api/checkout/options').length).toBe(2)
    expect(wrapper.find('[data-test="payment-click"]').exists()).toBe(false)
    expect(useCheckoutStore().form.payment).toBe('cash')
  })
})

describe('F-404 order page Click button', () => {
  it('shows the pay button with the amount due and opens the link', async () => {
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })
    backend()
    const { wrapper } = await mountAt('/orders/o1')
    expect(wrapper.get('[data-test="order-click-due"]').text()).toBe('Toʻlanishi kerak: 68 000 soʻm')
    expect(wrapper.get('[data-test="order-click-pay"]').text()).toContain('Click orqali toʻlash')
    await wrapper.get('[data-test="order-click-pay"]').trigger('click')
    await flushPromises()
    expect(assign).toHaveBeenCalledWith('https://my.click.uz/services/pay?amount=68000')
  })

  it('shows the refusal when the link is unavailable', async () => {
    backend({ link: () => json({ code: 'payment.click_unavailable', message: 'x', fields: null }, 409) })
    const { wrapper } = await mountAt('/orders/o1')
    await wrapper.get('[data-test="order-click-pay"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="order-click-error"]').text()).toBe('Click orqali toʻlov hozir mavjud emas.')
    expect((wrapper.get('[data-test="order-click-pay"]').element as HTMLButtonElement).disabled).toBe(false)
  })

  it('drops the pay button after the status version changes because the order got paid', async () => {
    let paid = false
    const current = () => order({ payment_method: 'click', amount_paid: paid ? 68000 : 0, amount_due: paid ? 0 : 68000, payment_status: paid ? 'paid' : 'unpaid', version: paid ? '2' : '1' })
    backend({ current, status: () => json({ status: 'confirmed', version: paid ? '2' : '1', changed: paid }) })
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      const { wrapper } = await mountAt('/orders/o1')
      expect(wrapper.find('[data-test="order-click-pay"]').exists()).toBe(true)
      paid = true
      await vi.advanceTimersByTimeAsync(10_000)
      await flushPromises()
      expect(wrapper.find('[data-test="order-click-pay"]').exists()).toBe(false)
      expect(wrapper.find('[data-test="order-click-due"]').exists()).toBe(false)
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
    }
  })

  it('reloads the order when the Mini App becomes visible again after paying', async () => {
    let paid = false
    const current = () => order({ payment_method: 'click', amount_paid: paid ? 68000 : 0, amount_due: paid ? 0 : 68000, payment_status: paid ? 'paid' : 'unpaid' })
    const calls = backend({ current })
    const { wrapper } = await mountAt('/orders/o1')
    expect(wrapper.find('[data-test="order-click-pay"]').exists()).toBe(true)
    paid = true
    const before = calls.filter((call) => call.url === '/api/orders/o1').length
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(calls.filter((call) => call.url === '/api/orders/o1').length).toBeGreaterThan(before)
    expect(wrapper.find('[data-test="order-click-pay"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="order-click-due"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('hides the button when paid or cancelled', async () => {
    backend({ detail: order({ payment_method: 'click', amount_paid: 68000, amount_due: 0, payment_status: 'paid' }) })
    const paid = await mountAt('/orders/o1')
    expect(paid.wrapper.find('[data-test="order-click-pay"]').exists()).toBe(false)
    paid.wrapper.unmount()
    backend({ detail: order({ payment_method: 'click', amount_due: 68000, status: 'cancelled' }) })
    const cancelled = await mountAt('/orders/o1')
    expect(cancelled.wrapper.find('[data-test="order-click-pay"]').exists()).toBe(false)
  })
})

describe('F-404 dev simulate', () => {
  it('posts the order id and shows the Click result codes', async () => {
    const calls = backend()
    setActivePinia(createPinia())
    const i18n = createI18n({ legacy: false, locale: 'en', fallbackLocale, messages })
    const wrapper = mount(DevClickSimulate, { global: { plugins: [i18n, [Quasar, {}]], stubs } })
    await wrapper.get('[data-test="dev-click-order"]').setValue('o1')
    await wrapper.get('[data-test="dev-click-run"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.url === '/api/admin/dev/click/simulate')?.body).toEqual({ order_id: 'o1' })
    expect(wrapper.get('[data-test="dev-click-prepare"]').text()).toBe('Prepare: 0 (Success)')
    expect(wrapper.get('[data-test="dev-click-complete"]').text()).toBe('Complete: 0 (Success)')
  })
})
