// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import OrderDelivery from '../src/ui/admin/orders/OrderDelivery.vue'
import DeliveryLinkPage from '../src/ui/public/DeliveryLinkPage.vue'
import { messages } from '../src/core/i18n'
import { routes } from '../src/router/routes'
import { useSessionStore } from '../src/core/stores/session'
import { useAdminOrderStore } from '../src/core/stores/adminOrders'
import type { AdminOrderDetail } from '../src/core/api/adminOrders'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number, fields: Record<string, string> | null = null) => json({ code, message: code, fields }, status)

const calls: { url: string; method: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []
function stub(handler: (url: string, method: string) => Response | undefined) {
  calls.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : null })
    return handler(url, method) ?? fail('internal', 500)
  }))
}
const posts = () => calls.filter((call) => call.method === 'POST')
const stubs = { 'q-icon': true, 'q-spinner': true, YandexAssign: true }
const empty = { template: '<div />' }

function deliveryOf(overrides: Record<string, unknown> = {}) {
  return {
    id: 'd1', order_id: 'o1', order_number: 1042, order_status: 'out_for_delivery', provider: 'outside', status: 'picked_up',
    courier: null, courier_name: 'Damas 123', courier_phone: '+998 90 111 22 33', link_url: 'https://shop.test/d/tok1',
    customer_first_name: 'Zara', customer_phone: null, address: { lat: null, lng: null, landmark: 'Bozor', street: null, house: null, phone: null },
    bag_count: 2, payment_method: 'cash', payment_status: 'unpaid', total: 68000, amount_to_collect: 68000, cash_expected: 68000, cash_collected: null,
    problem: null, assigned_at: '2026-12-14T09:00:00Z', picked_up_at: '2026-12-14T09:00:00Z', delivered_at: null, failed_at: null, ...overrides
  }
}
function orderOf(status: string, delivery: unknown): AdminOrderDetail {
  return { id: 'o1', number: 1042, status, delivery } as unknown as AdminOrderDetail
}
const couriers = { items: [{ id: 'k1', name: 'Sam', telegram_linked: true, active_deliveries: 2, on_shift: true }, { id: 'k2', name: 'Ali', telegram_linked: false, active_deliveries: 0, on_shift: false }] }

async function mountPanel(order: AdminOrderDetail) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'sam', roles: ['operator'], locale: 'uz', impersonator: null } as unknown as Me
  const store = useAdminOrderStore()
  store.orderId = order.id
  store.order = order
  store.state = 'ready'
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: empty }, { path: '/staff/courier', name: 'staff-courier', component: empty }] })
  await router.push('/')
  const wrapper = mount(OrderDelivery, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, store }
}

const linkBody = {
  order_number: 1042, status: 'picked_up', provider: 'outside', customer_first_name: 'Zara', customer_phone: '+998 90 123 45 67',
  address: { landmark: 'Bozor yonida', street: 'Navoiy', house: '12', lat: '40.78', lng: '72.34', phone: null }, bag_count: 2, amount_to_collect: 68000,
  payment_method: 'cash', courier_name: 'Damas 123', store_name: 'Namuna doʻkon', store_phone: '+998 90 000 00 00', delivered_at: null, can_act: true
}

async function mountLink(path = '/d/tok1') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/d/:token', component: DeliveryLinkPage }] })
  await router.push(path)
  const wrapper = mount(DeliveryLinkPage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe('assign panel choices', () => {
  it('assigns a store courier with one tap', async () => {
    stub((url) => {
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === '/api/admin/orders/o1/delivery') return json(orderOf('packed', deliveryOf({ provider: 'own', status: 'assigned', courier: { id: 'k2', name: 'Ali', phone: null }, courier_name: 'Ali', courier_phone: null, link_url: null })))
      return undefined
    })
    const { wrapper } = await mountPanel(orderOf('packed', null))
    expect(wrapper.get('[data-test="choice-store"] h4').text()).toBe('Doʻkon kuryeri')
    const sam = wrapper.get('[data-test="assign-courier-k1"]')
    expect(sam.text()).toContain('Sam')
    expect(sam.text()).toContain('Ishda')
    expect(sam.text()).toContain('2 ta faol')
    expect(wrapper.find('select').exists()).toBe(false)
    await wrapper.get('[data-test="assign-courier-k2"]').trigger('click')
    await flushPromises()
    expect(posts()).toEqual([{ url: '/api/admin/orders/o1/delivery', method: 'POST', body: { courier_id: 'k2' } }])
    expect(wrapper.get('[data-test="delivery-courier"]').text()).toBe('Ali')
    expect(wrapper.find('[data-test="assign-panel"]').exists()).toBe(false)
    await wrapper.get('[data-test="change-courier"]').trigger('click')
    expect(wrapper.get('[data-test="assign-panel"] h3').text()).toBe('Boshqa kuryerga berish')
  })

  it('hands the order to an outside courier with name and phone and shows field errors', async () => {
    let refuse = true
    stub((url) => {
      if (url === '/api/admin/couriers') return json(couriers)
      if (url === '/api/admin/orders/o1') return json(orderOf('packed', null))
      if (url === '/api/admin/orders/o1/delivery/outside') return refuse ? fail('delivery.outside_invalid', 422, { name: 'length', phone: 'invalid' }) : json(orderOf('out_for_delivery', deliveryOf()))
      return undefined
    })
    const { wrapper } = await mountPanel(orderOf('packed', null))
    expect(wrapper.get('[data-test="choice-outside"] h4').text()).toBe('Taksi yoki boshqa kuryer')
    expect(wrapper.get('[data-test="outside-phone"]').attributes('inputmode')).toBe('tel')
    await wrapper.get('[data-test="outside-assign"]').trigger('click')
    expect(posts()).toHaveLength(0)
    expect(wrapper.find('[data-test="outside-name-error"]').exists()).toBe(true)
    await wrapper.get('[data-test="outside-name"]').setValue(' Damas 123 ')
    await wrapper.get('[data-test="outside-phone"]').setValue('12')
    await wrapper.get('[data-test="outside-assign"]').trigger('click')
    await flushPromises()
    expect(posts()).toEqual([{ url: '/api/admin/orders/o1/delivery/outside', method: 'POST', body: { name: 'Damas 123', phone: '12' } }])
    expect(wrapper.get('[data-test="outside-name-error"]').text()).toBe(messages.uz.assignChoice.nameError)
    expect(wrapper.get('[data-test="outside-phone-error"]').text()).toBe(messages.uz.assignChoice.phoneError)
    expect(wrapper.find('[data-test="delivery-card"]').exists()).toBe(false)
    refuse = false
    await wrapper.get('[data-test="outside-phone"]').setValue('+998 90 111 22 33')
    await wrapper.get('[data-test="outside-assign"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="delivery-courier"]').text()).toBe('Damas 123')
    expect(wrapper.get('[data-test="delivery-courier-phone"]').attributes('href')).toBe('tel:+998901112233')
    expect(wrapper.find('[data-test="assign-panel"]').exists()).toBe(false)
  })

  it('shows the courier link with copy, share and SMS', async () => {
    const writeText = vi.fn(async () => undefined)
    const share = vi.fn(async () => undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText }, share })
    stub(() => undefined)
    const { wrapper } = await mountPanel(orderOf('out_for_delivery', deliveryOf()))
    expect(wrapper.get('[data-test="delivery-link"] h3').text()).toBe('Kuryer uchun havola')
    expect(wrapper.get('[data-test="delivery-link-url"]').text()).toBe('https://shop.test/d/tok1')
    await wrapper.get('[data-test="delivery-link-copy"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('https://shop.test/d/tok1')
    expect(wrapper.get('[data-test="delivery-link-copied"]').text()).toBe('Nusxa olindi')
    await wrapper.get('[data-test="delivery-link-share"]').trigger('click')
    expect(share).toHaveBeenCalledWith(expect.objectContaining({ url: 'https://shop.test/d/tok1' }))
    const sms = wrapper.get('[data-test="delivery-link-sms"]').attributes('href') ?? ''
    expect(sms.startsWith('sms:+998901112233?body=')).toBe(true)
    expect(decodeURIComponent(sms)).toContain('https://shop.test/d/tok1')
  })

  it('tells the operator when copying fails and hides the link without a url', async () => {
    vi.stubGlobal('navigator', { clipboard: { writeText: vi.fn(async () => { throw new Error('denied') }) } })
    stub(() => undefined)
    const { wrapper, store } = await mountPanel(orderOf('out_for_delivery', deliveryOf()))
    expect(wrapper.find('[data-test="delivery-link-share"]').exists()).toBe(false)
    await wrapper.get('[data-test="delivery-link-copy"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="delivery-link-copy-failed"]').exists()).toBe(true)
    store.order = orderOf('out_for_delivery', deliveryOf({ link_url: null }))
    await flushPromises()
    expect(wrapper.find('[data-test="delivery-link"]').exists()).toBe(false)
  })

  it('lets staff mark an outside delivery delivered with the cash amount', async () => {
    let done = false
    stub((url) => {
      if (url === '/api/staff/courier/deliveries/d1/delivered') { done = true; return json(deliveryOf({ status: 'delivered' })) }
      if (url === '/api/admin/orders/o1') return json(orderOf(done ? 'delivered' : 'out_for_delivery', deliveryOf(done ? { status: 'delivered', cash_collected: 68000 } : {})))
      return undefined
    })
    const { wrapper } = await mountPanel(orderOf('out_for_delivery', deliveryOf()))
    await wrapper.get('[data-test="behalf-delivered"]').trigger('click')
    expect((wrapper.get('[data-test="behalf-cash"]').element as HTMLInputElement).value).toBe('68000')
    await wrapper.get('[data-test="behalf-deliver-confirm"]').trigger('click')
    await flushPromises()
    expect(posts()).toEqual([{ url: '/api/staff/courier/deliveries/d1/delivered', method: 'POST', body: { cash_collected: 68000 } }])
    expect(wrapper.get('[data-test="delivery-status"]').text()).toContain('Yetkazildi')
    expect(wrapper.find('[data-test="delivery-behalf"]').exists()).toBe(false)
  })

  it('keeps the delivery open when the staff close fails', async () => {
    stub((url) => {
      if (url === '/api/staff/courier/deliveries/d1/delivered') return fail('delivery.illegal_state', 409)
      if (url === '/api/admin/orders/o1') return json(orderOf('out_for_delivery', deliveryOf()))
      return undefined
    })
    const { wrapper, store } = await mountPanel(orderOf('out_for_delivery', deliveryOf()))
    await wrapper.get('[data-test="behalf-delivered"]').trigger('click')
    await wrapper.get('[data-test="behalf-deliver-confirm"]').trigger('click')
    await flushPromises()
    expect(store.actionErrorCode).toBe('delivery.illegal_state')
    expect(wrapper.get('[data-test="delivery-status"]').text()).toContain('Yoʻlda')
    expect(wrapper.find('[data-test="delivery-behalf"]').exists()).toBe(true)
  })
})

describe('public delivery link page', () => {
  it('is a public route outside the layouts', () => {
    const route = routes.find((item) => item.path === '/d/:token')
    expect(route?.meta?.area).toBe('public')
    expect(route?.children).toBeUndefined()
  })

  it('renders the card for the driver', async () => {
    stub((url) => (url === '/api/public/delivery/tok1' ? json(linkBody) : undefined))
    const wrapper = await mountLink()
    expect(wrapper.get('[data-test="link-number"]').text()).toContain('1042')
    expect(wrapper.get('[data-test="link-store"]').text()).toBe('Namuna doʻkon')
    expect(wrapper.get('[data-test="link-name"]').text()).toBe('Zara')
    expect(wrapper.get('[data-test="link-phone"]').attributes('href')).toBe('tel:+998901234567')
    expect(wrapper.get('[data-test="link-landmark"]').text()).toContain('Bozor yonida')
    expect(wrapper.get('[data-test="link-map"]').attributes('href')).toContain('40.78')
    expect(wrapper.get('[data-test="link-map"]').text()).toBe('Xaritada ochish')
    expect(wrapper.get('[data-test="link-bags"]').text()).toContain('2')
    expect(wrapper.get('[data-test="link-amount"]').text()).toContain('68 000')
    expect(wrapper.find('[data-test="link-picked-up"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="link-delivered"]').text()).toContain('Yetkazdim')
    expect(wrapper.get('[data-test="link-problem"]').text()).toContain('Muammo')
  })

  it('shows paid and the pick-up button for a store courier', async () => {
    let body = { ...linkBody, provider: 'own', status: 'assigned', amount_to_collect: 0, can_act: false }
    stub((url, method) => {
      if (url === '/api/public/delivery/tok1/picked-up' && method === 'POST') { body = { ...body, status: 'picked_up', can_act: true }; return json(body) }
      return url === '/api/public/delivery/tok1' ? json(body) : undefined
    })
    const wrapper = await mountLink()
    expect(wrapper.get('[data-test="link-paid"]').text()).toContain('Toʻlangan')
    expect(wrapper.find('[data-test="link-delivered"]').exists()).toBe(false)
    await wrapper.get('[data-test="link-picked-up"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="link-picked-up"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="link-delivered"]').exists()).toBe(true)
  })

  it('posts the edited cash on Yetkazdim and shows the done state', async () => {
    stub((url, method) => {
      if (url === '/api/public/delivery/tok1/delivered' && method === 'POST') return json({ ...linkBody, status: 'delivered', can_act: false, delivered_at: '2026-12-14T10:00:00Z' })
      return url === '/api/public/delivery/tok1' ? json(linkBody) : undefined
    })
    const wrapper = await mountLink()
    await wrapper.get('[data-test="link-delivered"]').trigger('click')
    const cash = wrapper.get('[data-test="link-cash"]')
    expect((cash.element as HTMLInputElement).value).toBe('68000')
    await cash.setValue('abc')
    expect(wrapper.get('[data-test="link-deliver-confirm"]').attributes('disabled')).toBeDefined()
    await cash.setValue('65000')
    await wrapper.get('[data-test="link-deliver-confirm"]').trigger('click')
    await flushPromises()
    expect(posts()).toEqual([{ url: '/api/public/delivery/tok1/delivered', method: 'POST', body: { cash_collected: 65000 } }])
    expect(wrapper.get('[data-test="link-done"]').text()).toContain('Yetkazildi, rahmat!')
    expect(wrapper.find('[data-test="link-delivered"]').exists()).toBe(false)
  })

  it('keeps the buttons and shows the translated error when delivering fails', async () => {
    stub((url, method) => {
      if (method === 'POST') return fail('delivery.illegal_state', 409)
      return url === '/api/public/delivery/tok1' ? json(linkBody) : undefined
    })
    const wrapper = await mountLink()
    await wrapper.get('[data-test="link-delivered"]').trigger('click')
    await wrapper.get('[data-test="link-deliver-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="link-action-error"]').text()).toBe(messages.uz.errors.delivery.illegal_state)
    expect(wrapper.find('[data-test="link-done"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="link-deliver-confirm"]').exists()).toBe(true)
  })

  it('records a problem with a reason and note', async () => {
    stub((url, method) => {
      if (url === '/api/public/delivery/tok1/problem' && method === 'POST') return json({ ...linkBody, status: 'failed', can_act: false })
      return url === '/api/public/delivery/tok1' ? json(linkBody) : undefined
    })
    const wrapper = await mountLink()
    await wrapper.get('[data-test="link-problem"]').trigger('click')
    expect(wrapper.get('[data-test="link-problem-confirm"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="link-reason-no_answer"]').setValue(true)
    await wrapper.get('[data-test="link-note"]').setValue(' uyda yoʻq ')
    await wrapper.get('[data-test="link-problem-confirm"]').trigger('click')
    await flushPromises()
    expect(posts()).toEqual([{ url: '/api/public/delivery/tok1/problem', method: 'POST', body: { reason: 'no_answer', note: 'uyda yoʻq' } }])
    expect(wrapper.get('[data-test="link-failed"]').text()).toContain('Muammo qayd etildi')
    expect(wrapper.get('[data-test="link-store-phone"]').attributes('href')).toBe('tel:+998900000000')
  })

  it('shows a friendly state for an invalid link without trying to refresh a session', async () => {
    stub((url) => (url === '/api/public/delivery/bad' ? fail('delivery.link_invalid', 404) : undefined))
    const wrapper = await mountLink('/d/bad')
    expect(wrapper.get('[data-test="link-invalid"]').text()).toContain('Havola eskirgan yoki notoʻgʻri')
    expect(wrapper.find('[data-test="link-card"]').exists()).toBe(false)
    expect(calls.map((call) => call.url)).toEqual(['/api/public/delivery/bad'])
  })

  it('does not refresh the session on a 401 and offers retry on other errors', async () => {
    let broken = true
    stub((url) => (url === '/api/public/delivery/tok1' ? (broken ? fail('auth.session_expired', 401) : json(linkBody)) : undefined))
    const wrapper = await mountLink()
    expect(calls.map((call) => call.url)).toEqual(['/api/public/delivery/tok1'])
    expect(wrapper.find('[data-test="link-error"]').exists()).toBe(true)
    broken = false
    await wrapper.get('[data-test="link-retry"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="link-card"]').exists()).toBe(true)
  })
})
