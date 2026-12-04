// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'

import OrderPage from '../src/ui/admin/orders/OrderPage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { useAdminOrderStore } from '../src/core/stores/adminOrders'
import { adminOrdersApi } from '../src/core/api/adminOrders'
import { createApiClient } from '../src/core/api/client'
import { distanceKm, yandexStage } from '../src/core/domain/yandex'

import type { Delivery } from '../src/core/api/courier'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

function delivery(overrides: Partial<Delivery> = {}): Delivery {
  return {
    id: 'd1', order_id: 'o1', order_number: 1042, order_status: 'packed', provider: 'own', status: 'assigned',
    courier: { id: 'u1', name: 'Sam', phone: null }, customer_first_name: 'Zara', customer_phone: '+998 90 123 45 67',
    address: { lat: '40.78', lng: '72.34', landmark: 'Bozor yonida', street: 'Navoiy', house: '12', phone: null },
    bag_count: 2, payment_method: 'cash', payment_status: 'unpaid', total: 68000, amount_to_collect: 68000, cash_expected: 68000,
    cash_collected: null, problem: null, assigned_at: '2026-11-19T09:00:00Z', picked_up_at: null, delivered_at: null, failed_at: null, ...overrides
  }
}

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response> | undefined
const posts: { url: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []

function stubApi(handler: Handler) {
  posts.length = 0
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') posts.push({ url, body: init.body ? JSON.parse(String(init.body)) : null })
    return (await handler(url, init)) ?? fail('internal', 500)
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

async function mountPage(component: unknown, path: string, roles: string[] = ['courier']) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'sam', roles, locale: 'uz', impersonator: null } as unknown as Me
  const empty = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: empty }, { path: '/admin/orders/:id', component: empty }, { path: '/admin/orders', name: 'admin-orders', component: empty }, { path: '/staff/picking/:id/slip', name: 'staff-pick-slip', component: empty }] })
  await router.push(path)
  const wrapper = mount(component as typeof OrderPage, {
    attachTo: document.body,
    global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } } }
  })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})
function adminOrder(status: string, deliveryValue: Delivery | null) {
  return {
    id: 'o1', number: 1042, status, placed_at: '2026-11-19T08:00:00Z', source: 'catalog', customer: { id: 'c1', name: 'Zara', phone: null }, substitution_policy: 'call_me',
    payment_method: 'cash', payment_status: 'unpaid', address: { lat: null, lng: null, landmark: 'Bozor', street: null, house: null, phone: null, label: null },
    delivery_zone_id: null, delivery_zone_name: null, subtotal: 60000, delivery_fee: 8000, total: 68000, note: null, items: [], events: [], allowed_events: [], packing: null, delivery: deliveryValue
  }
}

const yandexApi = (overrides: Partial<Delivery> = {}) => delivery({ provider: 'yandex', courier: null, tracking_url: null, external_id: 'claim-1', fee: null, booking: 'api', external_status: null, ...overrides })
const couriers = { items: [{ id: 'k1', name: 'Sam', telegram_linked: true, active_deliveries: 0 }] }
const failWith = (code: string, status: number, fields: Record<string, string>) => json({ code, message: code, fields }, status)
const estimateUrl = '/api/admin/orders/o1/delivery/yandex/estimate'
const assignUrl = '/api/admin/orders/o1/delivery/yandex'

describe('yandex stage grouping', () => {
  it.each([
    [null, 'booking'], ['new', 'booking'], ['accepted', 'booking'], ['performer_lookup', 'searching'], ['performer_found', 'to_shop'],
    ['pickup_arrived', 'to_shop'], ['pickuped', 'picked_up'], ['delivery_arrived', 'at_customer'], ['pay_waiting', 'at_customer'],
    ['delivered_finish', 'delivered'], ['returning', 'returning'], ['returned_finish', 'returning'], ['cancelled_by_taxi', 'cancelled'],
    ['performer_not_found', 'failed'], ['estimating_failed', 'failed'], ['something_new', null], ['toString', null]
  ])('maps %s to %s', (status, stage) => {
    expect(yandexStage(status)).toBe(stage)
  })
  it('formats distance in km with one decimal', () => {
    expect(distanceKm(3450)).toBe('3.5')
    expect(distanceKm(null)).toBe(null)
  })
})

describe('yandex api mode assignment', () => {
  it('shows price, ETA and distance and calls the courier without a link', async () => {
    let order = adminOrder('packed', null)
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(order)
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === estimateUrl) return json({ price: 24500, eta_minutes: 18, distance_meters: 3450 })
      if (url === assignUrl) { order = adminOrder('packed', yandexApi()); return json(order) }
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.get('[data-test="yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="yandex-url"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="yandex-estimate-price"]').text()).toBe('24 500 soʻm')
    expect(wrapper.get('[data-test="yandex-estimate-eta"]').text()).toBe('18 daqiqa')
    expect(wrapper.get('[data-test="yandex-estimate-distance"]').text()).toBe('3.5 km')
    await wrapper.get('[data-test="yandex-estimate-button"]').trigger('click')
    await flushPromises()
    expect(posts.filter((post) => post.url === estimateUrl).length).toBe(2)
    await wrapper.get('[data-test="yandex-call"]').trigger('click')
    await flushPromises()
    expect(posts.filter((post) => post.url === assignUrl)).toEqual([{ url: assignUrl, body: {} }])
    expect(wrapper.find('[data-test="yandex-dialog"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="yandex-stage"]').text()).toContain('Buyurtma berilmoqda')
    expect(wrapper.find('[data-test="yandex-open"]').exists()).toBe(false)
  })

  it('falls back to the manual link form when the API mode is off', async () => {
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('packed', null))
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === estimateUrl) return failWith('delivery.yandex_api_unavailable', 409, {})
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.get('[data-test="yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="yandex-url"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="yandex-call"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="yandex-estimate-button"]').exists()).toBe(false)
  })

  it('shows unavailable on the price and the Yandex code on a refused call', async () => {
    let estimateFails = true
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('packed', null))
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === estimateUrl) return estimateFails ? failWith('delivery.yandex_unavailable', 503, {}) : failWith('delivery.yandex_rejected', 409, { yandex_code: 'no_delivery_area' })
      if (url === assignUrl) return failWith('delivery.yandex_rejected', 409, { yandex_code: 'too_far' })
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.get('[data-test="yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="yandex-estimate-error"]').text()).toBe('Yandex hozir javob bermayapti. Birozdan keyin qayta urinib koʻring.')
    estimateFails = false
    await wrapper.get('[data-test="yandex-estimate-button"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="yandex-estimate-error"]').text()).toBe('Yandex rad etdi (kod: no_delivery_area).')
    await wrapper.get('[data-test="yandex-call"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="yandex-error"]').text()).toBe('Yandex rad etdi (kod: too_far).')
    expect(wrapper.find('[data-test="yandex-dialog"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="yandex-delivery"]').exists()).toBe(false)
  })

  it('explains prepayment on a call in api mode', async () => {
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('packed', null))
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === estimateUrl) return json({ price: 24500, eta_minutes: null, distance_meters: null })
      if (url === assignUrl) return failWith('delivery.prepayment_required', 409, { amount_due: '68000' })
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.get('[data-test="yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="yandex-estimate-eta"]').exists()).toBe(false)
    await wrapper.get('[data-test="yandex-call"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="yandex-prepayment"]').text()).toContain('68 000 soʻm')
  })
})

describe('yandex api estimate ordering', () => {
  it('ignores a stale estimate that arrives after a newer one', async () => {
    setActivePinia(createPinia())
    const store = useAdminOrderStore()
    store.orderId = 'o1'
    const resolvers: ((value: Response) => void)[] = []
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((resolve) => resolvers.push(resolve))))
    const client = adminOrdersApi(createApiClient())
    const first = store.estimateYandex(client)
    const second = store.estimateYandex(client)
    resolvers[1]?.(json({ price: 30000, eta_minutes: 10, distance_meters: 1000 }))
    await second
    resolvers[0]?.(json({ price: 11111, eta_minutes: 99, distance_meters: 9999 }))
    await first
    expect(store.estimate?.price).toBe(30000)
    expect(store.yandexMode).toBe('api')
  })

  it('forgets the mode and price when another order loads', async () => {
    setActivePinia(createPinia())
    const store = useAdminOrderStore()
    store.yandexMode = 'api'
    store.estimate = { price: 1, eta_minutes: null, distance_meters: null }
    vi.stubGlobal('fetch', vi.fn(async () => json(adminOrder('packed', null))))
    await store.load('o2', adminOrdersApi(createApiClient()))
    expect(store.yandexMode).toBe('unknown')
    expect(store.estimate).toBe(null)
  })
})

describe('yandex api delivery block', () => {
  it.each([
    ['performer_lookup', 'Kuryer qidirilmoqda'], ['performer_found', 'Kuryer doʻkonga kelmoqda'], ['pickuped', 'Kuryer olib ketdi'],
    ['delivery_arrived', 'Kuryer mijoz oldida'], ['delivered_finish', 'Yetkazildi'], ['returning', 'Qaytarilmoqda'], ['cancelled_by_taxi', 'Bekor qilindi'], ['failed', 'Yandex bajara olmadi']
  ])('labels %s and hides the manual buttons', async (status, label) => {
    const picked = ['pickuped', 'delivery_arrived', 'returning'].includes(status)
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder(picked ? 'out_for_delivery' : 'packed', yandexApi({ status: picked ? 'picked_up' : 'assigned', external_status: status, tracking_url: 'https://go.yandex/route/x' })))
      if (url === '/api/admin/couriers') return json(couriers)
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(wrapper.get('[data-test="yandex-stage"]').text()).toContain(label)
    expect(wrapper.get('[data-test="yandex-link"]').attributes('href')).toBe('https://go.yandex/route/x')
    expect(wrapper.find('[data-test="yandex-picked-up"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="yandex-delivered"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="yandex-failed"]').exists()).toBe(false)
  })

  it('keeps the manual buttons for a manual booking', async () => {
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('packed', yandexApi({ booking: 'manual', tracking_url: 'https://go.yandex/route/x' })))
      if (url === '/api/admin/couriers') return json(couriers)
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(wrapper.find('[data-test="yandex-stage"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="yandex-picked-up"]').exists()).toBe(true)
  })
})
