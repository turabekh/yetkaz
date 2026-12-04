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

import { parseYandexFee, trackingUrlProblem } from '../src/core/domain/yandex'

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
    if (url.endsWith('/delivery/yandex/estimate')) return fail('delivery.yandex_api_unavailable', 409)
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

const yandex = (overrides: Partial<Delivery> = {}) => delivery({ provider: 'yandex', courier: null, tracking_url: 'https://go.yandex/route/abc', external_id: 'Y-77', fee: 15000, ...overrides })
const couriers = { items: [{ id: 'k1', name: 'Sam', telegram_linked: true, active_deliveries: 0 }] }
const failWith = (code: string, status: number, fields: Record<string, string>) => json({ code, message: code, fields }, status)

describe('yandex input rules', () => {
  it.each([['', 'required'], ['http://go.yandex/x', 'invalid'], ['not a url', 'invalid'], [`https://go.yandex/${'a'.repeat(500)}`, 'length'], ['https://go.yandex/x', null]])('checks %s', (text, problem) => {
    expect(trackingUrlProblem(text)).toBe(problem)
  })
  it.each([['', null], ['15 000', 15000], ['0', 0], ['-1', 'invalid'], ['1.5', 'invalid']])('parses fee %s', (text, value) => {
    expect(parseYandexFee(text)).toBe(value)
  })
})

describe('yandex assignment on the admin order page', () => {
  it('assigns Yandex with link, reference and cost and then shows the Yandex block', async () => {
    let order = adminOrder('packed', null)
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(order)
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === '/api/admin/orders/o1/delivery/yandex') { order = adminOrder('packed', yandex()); return json(order) }
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(wrapper.find('[data-test="yandex-dialog"]').exists()).toBe(false)
    await wrapper.get('[data-test="yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="yandex-fee-hint"]').text()).toBe('Bu doʻkon xarajati. Mijozga qoʻshilmaydi.')
    await wrapper.get('[data-test="yandex-url"]').setValue(' https://go.yandex/route/abc ')
    await wrapper.get('[data-test="yandex-ref"]').setValue('Y-77')
    await wrapper.get('[data-test="yandex-fee"]').setValue('15 000')
    await wrapper.get('[data-test="yandex-submit"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([{ url: '/api/admin/orders/o1/delivery/yandex', body: { tracking_url: 'https://go.yandex/route/abc', external_id: 'Y-77', fee: 15000 } }])
    expect(wrapper.find('[data-test="yandex-dialog"]').exists()).toBe(false)
    const link = wrapper.get('[data-test="yandex-link"]')
    expect(link.attributes('href')).toBe('https://go.yandex/route/abc')
    expect(link.attributes('target')).toBe('_blank')
    expect(link.attributes('rel')).toContain('noopener')
    expect(wrapper.get('[data-test="yandex-ref-text"]').text()).toBe('Yandex raqami: Y-77')
    expect(wrapper.get('[data-test="yandex-cost"]').text()).toContain('15 000 soʻm')
    expect(wrapper.find('[data-test="delivery-card"]').exists()).toBe(false)
  })

  it('refuses a bad link locally and shows the server host error without sending twice', async () => {
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('packed', null))
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === '/api/admin/orders/o1/delivery/yandex') return failWith('delivery.tracking_invalid', 422, { tracking_url: 'host' })
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.get('[data-test="yandex-open"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="yandex-url"]').setValue('http://go.yandex/x')
    await wrapper.get('[data-test="yandex-submit"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([])
    expect(wrapper.get('[data-test="yandex-url-error"]').text()).toBe('https bilan boshlanadigan Yandex havolasini kiriting.')
    await wrapper.get('[data-test="yandex-url"]').setValue('https://example.com/x')
    await wrapper.get('[data-test="yandex-fee"]').setValue('abc')
    await wrapper.get('[data-test="yandex-submit"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([])
    expect(wrapper.get('[data-test="yandex-fee-error"]').text()).toBe('Narxni butun soʻmda kiriting.')
    await wrapper.get('[data-test="yandex-fee"]').setValue('')
    await wrapper.get('[data-test="yandex-submit"]').trigger('click')
    await flushPromises()
    expect(posts.length).toBe(1)
    expect(wrapper.get('[data-test="yandex-url-error"]').text()).toBe('Bu Yandex havolasi emas.')
    expect(wrapper.find('[data-test="yandex-dialog"]').exists()).toBe(true)
  })

  it('explains the prepayment rule with the amount still due and keeps the dialog open', async () => {
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('packed', null))
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === '/api/admin/orders/o1/delivery/yandex') return failWith('delivery.prepayment_required', 409, { amount_due: '68000' })
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.get('[data-test="yandex-open"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="yandex-url"]').setValue('https://go.yandex/route/abc')
    await wrapper.get('[data-test="yandex-submit"]').trigger('click')
    await flushPromises()
    const alert = wrapper.get('[data-test="yandex-prepayment"]')
    expect(alert.text()).toContain('Avval toʻlov kerak')
    expect(alert.text()).toContain('68 000 soʻm')
    expect(alert.text()).toContain('Oʻtkazma olindi deb belgilang')
    expect(wrapper.find('[data-test="yandex-delivery"]').exists()).toBe(false)
  })
})

describe('yandex delivery status actions', () => {
  it('marks picked up, then delivered', async () => {
    let order = adminOrder('packed', yandex())
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(order)
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === '/api/admin/orders/o1/delivery/yandex/picked-up') { order = adminOrder('out_for_delivery', yandex({ status: 'picked_up', picked_up_at: '2026-11-19T09:30:00Z' })); return json(order) }
      if (url === '/api/admin/orders/o1/delivery/yandex/delivered') { order = adminOrder('delivered', yandex({ status: 'delivered', delivered_at: '2026-11-19T10:00:00Z' })); return json(order) }
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(wrapper.get('[data-test="yandex-status"]').text()).toContain('Kuryerga berildi')
    await wrapper.get('[data-test="yandex-picked-up"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="yandex-picked-up"]').exists()).toBe(false)
    await wrapper.get('[data-test="yandex-delivered"]').trigger('click')
    await flushPromises()
    expect(posts.map((post) => post.url)).toEqual(['/api/admin/orders/o1/delivery/yandex/picked-up', '/api/admin/orders/o1/delivery/yandex/delivered'])
    expect(wrapper.find('[data-test="yandex-delivered"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="yandex-failed"]').exists()).toBe(false)
  })

  it('offers Failed only after the Yandex courier picked up', async () => {
    let order = adminOrder('packed', yandex())
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(order)
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === '/api/admin/orders/o1/delivery/yandex/picked-up') { order = adminOrder('out_for_delivery', yandex({ status: 'picked_up', picked_up_at: '2026-11-19T09:30:00Z' })); return json(order) }
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(wrapper.find('[data-test="yandex-picked-up"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="yandex-failed"]').exists()).toBe(false)
    await wrapper.get('[data-test="yandex-picked-up"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="yandex-failed"]').text()).toContain('Yetkazilmadi')
  })

  it('records a failure with a reason and shows a wrong provider error from the server', async () => {
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('out_for_delivery', yandex({ status: 'picked_up' })))
      if (url === '/api/admin/orders/o1/delivery/yandex/failed') return failWith('delivery.wrong_provider', 409, {})
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.get('[data-test="yandex-failed"]').trigger('click')
    expect((wrapper.get('[data-test="yandex-fail-confirm"]').element as HTMLButtonElement).disabled).toBe(true)
    await wrapper.get('[data-test="yandex-reason-refused"]').setValue(true)
    await wrapper.get('[data-test="yandex-fail-note"]').setValue('  Eshik yopiq ')
    await wrapper.get('[data-test="yandex-fail-confirm"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([{ url: '/api/admin/orders/o1/delivery/yandex/failed', body: { reason: 'refused', note: 'Eshik yopiq' } }])
    expect(wrapper.get('[data-test="yandex-step-error"]').text()).toBe('Bu buyurtma Yandex bilan yuborilmagan.')
    expect(wrapper.find('[data-test="yandex-fail-sheet"]').exists()).toBe(true)
  })
})
