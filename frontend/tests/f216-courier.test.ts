// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import CourierPage from '../src/ui/staff/courier/CourierPage.vue'
import OrderPage from '../src/ui/admin/orders/OrderPage.vue'
import StaffHomePage from '../src/ui/staff/StaffHomePage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { useCourierStore } from '../src/core/stores/courier'
import { canAssign, parseCash } from '../src/core/domain/courier'
import { routes } from '../src/router/routes'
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
  const wrapper = mount(component as typeof CourierPage, {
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

describe('cash input rules', () => {
  it.each([['68000', 68000], ['68 000', 68000], ['0', 0], ['', null], ['-5', null], ['12.5', null], ['abc', null]])('parses %s', (text, value) => {
    expect(parseCash(text)).toBe(value)
  })
})

describe('courier page', () => {
  it('shows the active card with call, map, landmark, bags and amount', async () => {
    stubApi((url) => (url === '/api/staff/courier/deliveries' ? json({ items: [delivery()], cash_total: 0 }) : undefined))
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    expect(wrapper.find('[data-test="card-number"]').text()).toContain('1042')
    expect(wrapper.find('[data-test="card-name"]').text()).toBe('Zara')
    expect(wrapper.find('[data-test="courier-card"] [data-test="staff-chat-open"]').text()).toContain('Mijoz bilan yozishish')
    expect(wrapper.find('[data-test="card-phone"]').attributes('href')).toBe('tel:+998901234567')
    expect(wrapper.find('[data-test="card-map"]').attributes('href')).toContain('openstreetmap.org')
    expect(wrapper.find('[data-test="card-landmark"]').text()).toContain('Bozor yonida')
    expect(wrapper.find('[data-test="card-bags"]').text()).toContain('2')
    expect(wrapper.find('[data-test="card-amount"]').text()).toContain('68')
  })

  it('shows Toʻlangan and no cash input for a paid transfer and sends no cash', async () => {
    let current = delivery({ status: 'picked_up', payment_method: 'transfer', payment_status: 'paid', amount_to_collect: 0 })
    stubApi((url) => {
      if (url === '/api/staff/courier/deliveries') return json({ items: [current], cash_total: 0 })
      if (url.endsWith('/delivered')) { current = { ...current, status: 'delivered', cash_collected: 0 }; return json(current) }
      return undefined
    })
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    expect(wrapper.find('[data-test="card-paid"]').text()).toBe('Toʻlangan')
    await wrapper.find('[data-test="action-delivered"]').trigger('click')
    expect(wrapper.find('[data-test="cash-input"]').exists()).toBe(false)
    await wrapper.find('[data-test="deliver-confirm"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([{ url: '/api/staff/courier/deliveries/d1/delivered', body: {} }])
    expect(wrapper.findAll('[data-test="done-row"]')).toHaveLength(1)
  })

  it('picks up, then delivers with an edited cash amount and shows the done total', async () => {
    let current = delivery()
    let total = 0
    stubApi((url) => {
      if (url === '/api/staff/courier/deliveries') return json({ items: [current], cash_total: total })
      if (url.endsWith('/picked-up')) { current = { ...current, status: 'picked_up' }; return json(current) }
      if (url.endsWith('/delivered')) { current = { ...current, status: 'delivered', cash_collected: 65000 }; total = 65000; return json(current) }
      return undefined
    })
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    await wrapper.find('[data-test="action-picked-up"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="action-delivered"]').trigger('click')
    const input = wrapper.find('[data-test="cash-input"]')
    expect((input.element as HTMLInputElement).value).toBe('68000')
    await input.setValue('12.5')
    expect(wrapper.find('[data-test="cash-invalid"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="deliver-confirm"]').attributes('disabled')).toBeDefined()
    await input.setValue('65000')
    await wrapper.find('[data-test="deliver-confirm"]').trigger('click')
    await flushPromises()
    expect(posts.map((p) => p.url)).toEqual(['/api/staff/courier/deliveries/d1/picked-up', '/api/staff/courier/deliveries/d1/delivered'])
    expect(posts[1]?.body).toEqual({ cash_collected: 65000 })
    expect(wrapper.find('[data-test="courier-empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="cash-total"]').text()).toContain('65')
  })

  it('reports a problem with a reason and note; a refused request shows the error and keeps the card', async () => {
    stubApi((url) => {
      if (url === '/api/staff/courier/deliveries') return json({ items: [delivery({ status: 'picked_up' })], cash_total: 0 })
      if (url.endsWith('/problem')) return fail('delivery.illegal_state', 409)
      return undefined
    })
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    await wrapper.find('[data-test="action-problem"]').trigger('click')
    expect(wrapper.findAll('input[type="radio"]')).toHaveLength(4)
    expect(wrapper.find('[data-test="problem-confirm"]').attributes('disabled')).toBeDefined()
    await wrapper.find('[data-test="reason-refused"]').setValue(true)
    await wrapper.find('[data-test="problem-note"]').setValue('  eshik yopiq ')
    await wrapper.find('[data-test="problem-confirm"]').trigger('click')
    await flushPromises()
    expect(posts[0]?.body).toEqual({ reason: 'refused', note: 'eshik yopiq' })
    expect(wrapper.find('[data-test="card-error"]').text()).toBe(messages.uz.errors.delivery.illegal_state)
    expect(wrapper.findAll('[data-test="courier-card"]')).toHaveLength(1)
  })

  it('shows loading error and empty states', async () => {
    stubApi(() => fail('internal', 500))
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    expect(wrapper.find('[data-test="courier-error"]').exists()).toBe(true)
  })

  it('polls every 30 s while visible and stops after unmount', async () => {
    vi.useFakeTimers()
    const fetchFn = stubApi(() => json({ items: [], cash_total: 0 }))
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    expect(wrapper.find('[data-test="courier-empty"]').exists()).toBe(true)
    expect(fetchFn).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(30000)
    expect(fetchFn).toHaveBeenCalledTimes(2)
    window.dispatchEvent(new Event('focus'))
    await flushPromises()
    expect(fetchFn).toHaveBeenCalledTimes(3)
    wrapper.unmount()
    mounted.length = 0
    await vi.advanceTimersByTimeAsync(90000)
    window.dispatchEvent(new Event('focus'))
    expect(fetchFn).toHaveBeenCalledTimes(3)
  })
})

describe('courier store', () => {
  it('drops an out-of-order list response', async () => {
    setActivePinia(createPinia())
    const store = useCourierStore()
    let release: (value: unknown) => void = () => undefined
    const slow = new Promise((resolve) => { release = resolve })
    const client = {
      list: vi.fn().mockReturnValueOnce(slow).mockResolvedValueOnce({ items: [delivery({ id: 'new' })], cash_total: 0 }),
      setShift: vi.fn(), take: vi.fn(), pickedUp: vi.fn(), delivered: vi.fn(), problem: vi.fn()
    }
    const first = store.load(client)
    await store.load(client)
    release({ items: [delivery({ id: 'old' })], cash_total: 0 })
    await first
    expect(store.items.map((item) => item.id)).toEqual(['new'])
  })

  it('forgets courier A deliveries when B signs in, even with a response in flight', async () => {
    setActivePinia(createPinia())
    const store = useCourierStore()
    let release: (value: unknown) => void = () => undefined
    const slow = new Promise((resolve) => { release = resolve })
    store.items = [delivery()]
    store.state = 'ready'
    const client = { list: vi.fn().mockReturnValue(slow), setShift: vi.fn(), take: vi.fn(), pickedUp: vi.fn(), delivered: vi.fn(), problem: vi.fn() }
    const pending = store.load(client)
    store.resetForSession()
    release({ items: [delivery({ id: 'a2' })], cash_total: 5 })
    await pending
    expect(store.items).toEqual([])
    expect(store.cashTotal).toBe(0)
  })
})

describe('route gating and entry points', () => {
  it('lets courier, picker, operator, owner and admin into /staff/courier only', () => {
    const staff = routes.find((route) => route.path === '/staff')
    const route = staff?.children?.find((child) => child.path === 'courier')
    expect(route?.meta?.roles).toEqual(['courier', 'picker', 'operator', 'owner', 'admin'])
  })

  it('shows the courier tile to a courier and a picker and not to a cashier', async () => {
    stubApi(() => undefined)
    const courier = await mountPage(StaffHomePage, '/staff', ['courier'])
    expect(courier.find('[data-test="tile-courier"]').exists()).toBe(true)
    const picker = await mountPage(StaffHomePage, '/staff', ['picker'])
    expect(picker.find('[data-test="tile-courier"]').exists()).toBe(true)
    const cashier = await mountPage(StaffHomePage, '/staff', ['cashier'])
    expect(cashier.find('[data-test="tile-courier"]').exists()).toBe(false)
  })
})

function adminOrder(status: string, deliveryValue: Delivery | null) {
  return {
    id: 'o1', number: 1042, status, placed_at: '2026-11-19T08:00:00Z', source: 'catalog', customer: { id: 'c1', name: 'Zara', phone: null }, substitution_policy: 'call_me',
    payment_method: 'cash', payment_status: 'unpaid', address: { lat: null, lng: null, landmark: 'Bozor', street: null, house: null, phone: null, label: null },
    delivery_zone_id: null, delivery_zone_name: null, subtotal: 60000, delivery_fee: 8000, total: 68000, note: null, items: [], events: [], allowed_events: [], packing: null, delivery: deliveryValue
  }
}

describe('admin order delivery', () => {
  it('assigns a packed order to a courier from the inline panel', async () => {
    let order = adminOrder('packed', null)
    stubApi((url) => {
      if (url === '/api/admin/orders/o1' ) return json(order)
      if (url === '/api/admin/couriers') return json({ items: [{ id: 'k1', name: 'Sam', telegram_linked: true, active_deliveries: 2 }, { id: 'k2', name: 'Ali', telegram_linked: false, active_deliveries: 0 }] })
      if (url === '/api/admin/orders/o1/delivery') { order = adminOrder('packed', delivery()); return json(order) }
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    const options = wrapper.findAll('[data-test="assign-courier"] option').map((o) => o.text())
    expect(options[1]).toBe('Sam — 2 ta faol — Telegram')
    expect(options[2]).toBe('Ali — 0 ta faol')
    expect(wrapper.find('[data-test="assign-confirm"]').attributes('disabled')).toBeDefined()
    await wrapper.find('[data-test="assign-courier"]').setValue('k2')
    expect(wrapper.find('[data-test="assign-telegram"]').text()).toContain(messages.uz.adminOrders.delivery.noTelegram)
    await wrapper.find('[data-test="assign-confirm"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([{ url: '/api/admin/orders/o1/delivery', body: { courier_id: 'k2' } }])
    expect(wrapper.find('[data-test="delivery-courier"]').text()).toBe('Sam')
    expect(wrapper.find('[data-test="delivery-status"]').text()).toContain('Kuryerga berildi')
    expect(wrapper.find('[data-test="assign-panel"] h3').text()).toBe('Boshqa kuryerga berish')
  })

  it('shows the refusal when assigning fails', async () => {
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('packed', null))
      if (url === '/api/admin/couriers') return json({ items: [{ id: 'k1', name: 'Sam', telegram_linked: true, active_deliveries: 0 }] })
      if (url === '/api/admin/orders/o1/delivery') return fail('delivery.courier_invalid', 422)
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.find('[data-test="assign-courier"]').setValue('k1')
    await wrapper.find('[data-test="assign-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="order-action-error"]').text()).toBe(messages.uz.errors.delivery.courier_invalid)
    expect(wrapper.find('[data-test="delivery-card"]').exists()).toBe(false)
  })

  it('shows a delivered card with cash collected vs expected, and a failed card with the reason', async () => {
    stubApi((url) => (url === '/api/admin/orders/o1' ? json(adminOrder('delivered', delivery({ status: 'delivered', cash_collected: 65000, delivered_at: '2026-11-19T10:00:00Z' }))) : undefined))
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(wrapper.find('[data-test="delivery-expected"]').text()).toContain('68')
    expect(wrapper.find('[data-test="delivery-collected"]').text()).toContain('65')
    expect(wrapper.find('[data-test="delivery-difference"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="assign-panel"]').exists()).toBe(false)

    stubApi((url) => (url === '/api/admin/orders/o1' ? json(adminOrder('delivery_failed', delivery({ status: 'failed', problem: { reason: 'wrong_address', note: 'yoʻq' } }))) : url === '/api/admin/couriers' ? json({ items: [] }) : undefined))
    const failed = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(failed.find('[data-test="delivery-problem"]').text()).toContain('Manzil notoʻgʻri')
    expect(failed.find('[data-test="couriers-empty"]').exists()).toBe(true)
  })
})

describe('F-216 fixes', () => {
  it.each([['packed', true], ['delivery_failed', true], ['out_for_delivery', false], ['picking', false], ['delivered', false], ['cancelled', false]])('canAssign(%s) is %s', (status, value) => {
    expect(canAssign(status)).toBe(value)
  })

  it('asks for cash on an unpaid transfer and sends cash_collected', async () => {
    let current = delivery({ status: 'picked_up', payment_method: 'transfer', payment_status: 'unpaid', amount_to_collect: 68000 })
    stubApi((url) => {
      if (url === '/api/staff/courier/deliveries') return json({ items: [current], cash_total: 0 })
      if (url.endsWith('/delivered')) { current = { ...current, status: 'delivered', cash_collected: 68000 }; return json(current) }
      return undefined
    })
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    expect(wrapper.find('[data-test="card-paid"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="card-amount"]').text()).toContain('68')
    await wrapper.find('[data-test="action-delivered"]').trigger('click')
    expect((wrapper.find('[data-test="cash-input"]').element as HTMLInputElement).value).toBe('68000')
    await wrapper.find('[data-test="deliver-confirm"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([{ url: '/api/staff/courier/deliveries/d1/delivered', body: { cash_collected: 68000 } }])
  })

  it('shows Toʻlangan for a paid cash order with nothing to collect', async () => {
    stubApi((url) => (url === '/api/staff/courier/deliveries' ? json({ items: [delivery({ payment_status: 'paid', amount_to_collect: 0 })], cash_total: 0 }) : undefined))
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    expect(wrapper.find('[data-test="card-paid"]').text()).toBe('Toʻlangan')
  })

  it('drops a cancelled delivery from the courier active list', async () => {
    stubApi((url) => (url === '/api/staff/courier/deliveries' ? json({ items: [delivery({ status: 'cancelled' })], cash_total: 0 }) : undefined))
    const wrapper = await mountPage(CourierPage, '/staff/courier')
    expect(wrapper.findAll('[data-test="courier-card"]')).toHaveLength(0)
    expect(wrapper.find('[data-test="courier-empty"]').exists()).toBe(true)
  })

  it('offers no assign panel on an out-for-delivery order and reassign on a failed order with a new assigned delivery', async () => {
    stubApi((url) => (url === '/api/admin/orders/o1' ? json(adminOrder('out_for_delivery', delivery({ status: 'picked_up' }))) : undefined))
    const onTheWay = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(onTheWay.find('[data-test="assign-panel"]').exists()).toBe(false)

    stubApi((url) => (url === '/api/admin/orders/o1' ? json(adminOrder('delivery_failed', delivery())) : url === '/api/admin/couriers' ? json({ items: [] }) : undefined))
    const failed = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(failed.find('[data-test="assign-panel"] h3').text()).toBe('Boshqa kuryerga berish')
  })

  it('shows a cancelled delivery clearly with no on-behalf actions', async () => {
    stubApi((url) => (url === '/api/admin/orders/o1' ? json(adminOrder('cancelled', delivery({ status: 'cancelled' }))) : undefined))
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    expect(wrapper.find('[data-test="delivery-cancelled"]').text()).toBe(messages.uz.adminOrders.delivery.cancelledNote)
    expect(wrapper.find('[data-test="delivery-status"]').text()).toContain('Bekor qilindi')
    expect(wrapper.find('[data-test="delivery-behalf"]').exists()).toBe(false)
  })

  it('marks picked up and delivered with cash on behalf of the courier', async () => {
    let current = delivery()
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder(current.status === 'delivered' ? 'delivered' : current.status === 'picked_up' ? 'out_for_delivery' : 'packed', current))
      if (url === '/api/admin/couriers') return json({ items: [] })
      if (url.endsWith('/picked-up')) { current = { ...current, status: 'picked_up' }; return json(current) }
      if (url.endsWith('/delivered')) { current = { ...current, status: 'delivered', cash_collected: 60000 }; return json(current) }
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.find('[data-test="behalf-picked-up"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="delivery-status"]').text()).toContain('Yoʻlda')
    await wrapper.find('[data-test="behalf-delivered"]').trigger('click')
    const input = wrapper.find('[data-test="behalf-cash"]')
    expect((input.element as HTMLInputElement).value).toBe('68000')
    await input.setValue('x')
    expect(wrapper.find('[data-test="behalf-deliver-confirm"]').attributes('disabled')).toBeDefined()
    await input.setValue('60000')
    await wrapper.find('[data-test="behalf-deliver-confirm"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([{ url: '/api/staff/courier/deliveries/d1/picked-up', body: null }, { url: '/api/staff/courier/deliveries/d1/delivered', body: { cash_collected: 60000 } }])
    expect(wrapper.find('[data-test="delivery-collected"]').text()).toContain('60')
    expect(wrapper.find('[data-test="delivery-behalf"]').exists()).toBe(false)
  })

  it('reports a problem on behalf; a refused request shows the error and keeps the sheet', async () => {
    let refuse = true
    stubApi((url) => {
      if (url === '/api/admin/orders/o1') return json(adminOrder('out_for_delivery', delivery({ status: 'picked_up' })))
      if (url.endsWith('/problem')) return refuse ? fail('delivery.illegal_state', 409) : json(delivery({ status: 'failed' }))
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1', ['operator'])
    await wrapper.find('[data-test="behalf-problem"]').trigger('click')
    expect(wrapper.find('[data-test="behalf-problem-confirm"]').attributes('disabled')).toBeDefined()
    await wrapper.find('[data-test="behalf-reason-no_answer"]').setValue(true)
    await wrapper.find('[data-test="behalf-note"]').setValue('  eshik yopiq  ')
    await wrapper.find('[data-test="behalf-problem-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="order-action-error"]').text()).toBe(messages.uz.errors.delivery.illegal_state)
    expect(wrapper.find('[data-test="behalf-problem-sheet"]').exists()).toBe(true)
    refuse = false
    await wrapper.find('[data-test="behalf-problem-confirm"]').trigger('click')
    await flushPromises()
    expect(posts.map((p) => p.body)).toEqual([{ reason: 'no_answer', note: 'eshik yopiq' }, { reason: 'no_answer', note: 'eshik yopiq' }])
    expect(wrapper.find('[data-test="behalf-problem-sheet"]').exists()).toBe(false)
  })
})
