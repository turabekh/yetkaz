// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import SlipPage from '../src/ui/staff/picking/SlipPage.vue'
import OrderPage from '../src/ui/admin/orders/OrderPage.vue'
import OperationsCard from '../src/ui/staff/operations/OperationsCard.vue'
import { messages } from '../src/core/i18n'
import { checklistEntry } from '../src/core/domain/packing'
import { useSessionStore } from '../src/core/stores/session'
import { useOrderSendStore } from '../src/core/stores/orderSend'
import type { OrderSendApi, SendState } from '../src/core/api/picking'
import type { BoardCard } from '../src/core/api/operations'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const slip = {
  id: 'o1', number: 7, status: 'packed', placed_at: '2026-11-19T09:30:00Z', customer: { first_name: 'Zara', phone: '+998 90 123 45 67' },
  address: { landmark: 'Bozor yonida', street: 'Navoiy', house: '12', phone: null }, note: null, lines: [], changes: [],
  original_subtotal: 18000, subtotal: 18000, delivery_fee: 10000, total: 28000, payment_method: 'cash', payment_status: 'unpaid',
  amount_to_collect: 28000, bag_count: 2, packed_at: '2026-11-19T10:05:00Z', packer_name: 'Ali'
}
const couriers = { items: [
  { id: 'c1', name: 'Sam', telegram_linked: true, active_deliveries: 2, on_shift: true },
  { id: 'c2', name: 'Zara', telegram_linked: false, active_deliveries: 0, on_shift: false }
] }
const nothing: SendState = { order_status: 'packed', delivery: null }
const toSam: SendState = { order_status: 'packed', delivery: { provider: 'own', status: 'assigned', courier_id: 'c1', courier_name: 'Sam', courier_phone: null, link_url: null } }
const toTaxi: SendState = { order_status: 'packed', delivery: { provider: 'outside', status: 'assigned', courier_id: null, courier_name: 'Damas 123', courier_phone: '+998901112233', link_url: '/d/abc' } }

type Reply = Response | Promise<Response> | undefined
const calls: { url: string; method: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []
function stub(handler: (url: string, method: string) => Reply) {
  calls.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : null })
    return (await handler(url, method)) ?? fail('internal', 500)
  }))
}
function slipApi(extra: (url: string, method: string) => Reply = () => undefined, state: SendState = nothing) {
  stub((url, method) => {
    const handled = extra(url, method)
    if (handled) return handled
    if (url.endsWith('/orders/o1/slip')) return json(slip)
    if (url.endsWith('/staff/picking/couriers')) return json(couriers)
    if (method === 'GET' && url.endsWith('/orders/o1/delivery')) return json(state)
    return undefined
  })
}
const posts = () => calls.filter((call) => call.method === 'POST')
const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' }, OrderChatButton: true, YandexAssign: true, OrderDelivery: true, OrderPayments: true, OrderRefund: true }
const empty = { template: '<div />' }

async function mountAt(component: unknown, path: string, roles: string[], props: Record<string, unknown> = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', store_id: 's1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/staff/courier', name: 'staff-courier', component: empty },
      { path: '/staff/picking', name: 'staff-picking', component: empty },
      { path: '/staff/picking/:id/slip', name: 'staff-pick-slip', component: empty },
      { path: '/staff/picking/:id', name: 'staff-pick-list', component: empty },
      { path: '/admin/orders', name: 'admin-orders', component: empty },
      { path: '/:rest(.*)*', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof SlipPage, { props, attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}
const mountSlip = (roles: string[] = ['picker']) => mountAt(SlipPage, '/staff/picking/o1/slip', roles)

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('send panel on the slip page', () => {
  it('loads the delivery state and the couriers and lists them above the slip', async () => {
    slipApi()
    const { wrapper } = await mountSlip()
    expect(calls.some((call) => call.url.endsWith('/staff/picking/orders/o1/delivery'))).toBe(true)
    expect(calls.some((call) => call.url.endsWith('/staff/picking/couriers'))).toBe(true)
    const panel = wrapper.get('[data-test="send-panel"]')
    expect(panel.classes()).toContain('no-print')
    expect(panel.text()).toContain('Joʻnatish')
    expect(panel.text()).toContain('Doʻkon kuryeri')
    expect(panel.text()).toContain('Taksi yoki boshqa kuryer')
    const sam = wrapper.get('[data-test="send-courier-c1"]')
    expect(sam.text()).toContain('Sam')
    expect(sam.text()).toContain('Ishda')
    expect(sam.text()).toContain('2 ta faol')
    expect(wrapper.get('[data-test="send-courier-c2"]').text()).toContain('Ishda emas')
    expect(wrapper.get('[data-test="send-store"] [data-test="self-deliver-action"]').text()).toContain('Oʻzim yetkazaman')
    expect(wrapper.get('[data-test="send-outside-phone"]').attributes('inputmode')).toBe('tel')
    expect(wrapper.get('[data-test="send-outside-submit"]').text()).toContain('Berib yuborish')
    const html = wrapper.html()
    expect(html.indexOf('data-test="send-panel"')).toBeLessThan(html.indexOf('data-test="slip"'))
    expect(wrapper.get('.slip__header [data-test="slip-print"]').classes()).toContain('app-button--quiet')
  })

  it('sends to a store courier with one tap, disables the buttons meanwhile and shows who has the order', async () => {
    let release: (value: Response) => void = () => undefined
    slipApi((url, method) => (method === 'POST' && url.endsWith('/orders/o1/send/courier') ? new Promise<Response>((resolve) => { release = resolve }) : undefined))
    const { wrapper } = await mountSlip()
    await wrapper.get('[data-test="send-courier-c1"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="send-courier-c1"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="send-courier-c1"]').attributes('aria-busy')).toBe('true')
    expect(wrapper.find('[data-test="send-courier-spinner"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="send-courier-c2"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="send-outside-submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="self-deliver-action"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="send-courier-c2"]').trigger('click')
    expect(posts()).toHaveLength(1)
    expect(posts()[0]).toMatchObject({ url: '/api/staff/picking/orders/o1/send/courier', body: { courier_id: 'c1' } })
    release(json(toSam))
    await flushPromises()
    expect(wrapper.find('[data-test="send-store"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="send-who"]').text()).toBe('Sam')
    expect(wrapper.get('[data-test="send-status"]').text()).toContain('Kuryerga berildi')
    expect(wrapper.find('[data-test="send-link"]').exists()).toBe(false)
  })

  it('shows the server error and keeps the choices when sending fails', async () => {
    slipApi((url, method) => (method === 'POST' && url.endsWith('/send/courier') ? fail('delivery.order_not_ready', 409) : undefined))
    const { wrapper } = await mountSlip()
    await wrapper.get('[data-test="send-courier-c1"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="send-error"]').text()).toBe('Buyurtma hali joʻnatishga tayyor emas.')
    expect(wrapper.find('[data-test="send-summary"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="send-courier-c1"]').attributes('disabled')).toBeUndefined()
  })

  it('validates the taxi form, posts name and phone and shows the link buttons with the absolute link', async () => {
    slipApi((url, method) => (method === 'POST' && url.endsWith('/orders/o1/send/outside') ? json(toTaxi) : undefined))
    const { wrapper } = await mountSlip()
    await wrapper.get('[data-test="send-outside-submit"]').trigger('click')
    await flushPromises()
    expect(posts()).toHaveLength(0)
    expect(wrapper.get('[data-test="send-error"]').text()).toBe('Kuryer ismi va telefonini tekshiring.')
    await wrapper.get('[data-test="send-outside-name"]').setValue(' Damas 123 ')
    await wrapper.get('[data-test="send-outside-submit"]').trigger('click')
    await flushPromises()
    expect(posts()).toHaveLength(0)
    await wrapper.get('[data-test="send-outside-phone"]').setValue('+998901112233')
    await wrapper.get('[data-test="send-outside-submit"]').trigger('click')
    await flushPromises()
    expect(posts()).toHaveLength(1)
    expect(posts()[0]).toMatchObject({ url: '/api/staff/picking/orders/o1/send/outside', body: { name: 'Damas 123', phone: '+998901112233' } })
    expect(wrapper.find('[data-test="send-error"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="send-who"]').text()).toBe('Damas 123')
    expect(wrapper.get('[data-test="send-outside-pill"]').text()).toContain('Tashqi kuryer')
    const phone = wrapper.get('[data-test="send-phone"]')
    expect(phone.attributes('href')).toBe('tel:+998901112233')
    expect(phone.text()).toContain('+998901112233')
    const absolute = `${window.location.origin}/d/abc`
    expect(wrapper.get('[data-test="send-link-url"]').text()).toBe(absolute)
    expect(wrapper.find('[data-test="send-link-copy"]').exists()).toBe(true)
    const sms = wrapper.get('[data-test="send-link-sms"]').attributes('href') ?? ''
    expect(sms.startsWith('sms:+998901112233?body=')).toBe(true)
    expect(decodeURIComponent(sms)).toContain(absolute)
  })

  it('copies the absolute link and offers share when the device supports it', async () => {
    const writeText = vi.fn(async () => undefined)
    const share = vi.fn(async () => undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText }, share })
    slipApi(undefined, toTaxi)
    const { wrapper } = await mountSlip()
    const absolute = `${window.location.origin}/d/abc`
    await wrapper.get('[data-test="send-link-copy"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith(absolute)
    expect(wrapper.get('[data-test="send-link-copied"]').text()).toContain('Nusxa olindi')
    await wrapper.get('[data-test="send-link-share"]').trigger('click')
    expect(share).toHaveBeenCalledWith(expect.objectContaining({ url: absolute }))
  })

  it('shows the server validation text when the taxi details are refused', async () => {
    slipApi((url, method) => (method === 'POST' && url.endsWith('/send/outside') ? fail('delivery.outside_invalid', 422) : undefined))
    const { wrapper } = await mountSlip()
    await wrapper.get('[data-test="send-outside-name"]').setValue('Taksi')
    await wrapper.get('[data-test="send-outside-phone"]').setValue('12')
    await wrapper.get('[data-test="send-outside-submit"]').trigger('click')
    await flushPromises()
    expect(posts()).toHaveLength(1)
    expect(wrapper.get('[data-test="send-error"]').text()).toBe('Kuryer ismi va telefonini tekshiring.')
    expect((wrapper.get('[data-test="send-outside-name"]').element as HTMLInputElement).value).toBe('Taksi')
  })

  it('shows only self-delivery and the reason when pickers may not assign', async () => {
    slipApi((url) => (url.endsWith('/staff/picking/couriers') ? fail('delivery.picker_assign_disabled', 409) : undefined))
    const { wrapper } = await mountSlip()
    expect(wrapper.get('[data-test="send-assign-disabled"]').text()).toBe('Kuryerga berishni operator bajaradi.')
    expect(wrapper.find('[data-test="self-deliver-action"]').exists()).toBe(true)
    expect(wrapper.find('[data-test^="send-courier-"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="send-outside"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="send-couriers-error"]').exists()).toBe(false)
  })

  it('shows the summary on load when the order already has a delivery', async () => {
    slipApi(undefined, { order_status: 'out_for_delivery', delivery: { provider: 'own', status: 'picked_up', courier_id: 'c1', courier_name: 'Sam', courier_phone: '+998907776655', link_url: null } })
    const { wrapper } = await mountSlip()
    expect(wrapper.get('[data-test="send-who"]').text()).toBe('Sam')
    expect(wrapper.get('[data-test="send-status"]').text()).toContain('Yoʻlda')
    expect(wrapper.get('[data-test="send-phone"]').attributes('href')).toBe('tel:+998907776655')
    expect(wrapper.find('[data-test="send-store"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="self-deliver-action"]').exists()).toBe(false)
  })

  it('offers the choices again when the last delivery failed', async () => {
    slipApi(undefined, { order_status: 'delivery_failed', delivery: { provider: 'own', status: 'failed', courier_id: 'c1', courier_name: 'Sam', courier_phone: null, link_url: null } })
    const { wrapper } = await mountSlip()
    expect(wrapper.find('[data-test="send-store"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="send-outside"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="send-next"]').exists()).toBe(false)
  })

  it('goes to the picking queue with the next order button', async () => {
    slipApi(undefined, toSam)
    const { wrapper, router } = await mountSlip()
    const next = wrapper.get('[data-test="send-next"]')
    expect(next.text()).toContain('Keyingi buyurtma')
    await next.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/staff/picking')
  })

  it('offers a retry when the delivery state fails to load and still lets the picker send', async () => {
    let broken = true
    slipApi((url, method) => (method === 'GET' && url.endsWith('/orders/o1/delivery') && broken ? fail('internal', 500) : undefined), toSam)
    const { wrapper } = await mountSlip()
    expect(wrapper.find('[data-test="send-load-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="send-courier-c1"]').exists()).toBe(true)
    broken = false
    await wrapper.get('[data-test="send-retry"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="send-load-error"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="send-who"]').text()).toBe('Sam')
  })
})

describe('order send store', () => {
  function fakeApi(over: Partial<OrderSendApi> = {}): OrderSendApi {
    return { couriers: async () => couriers, delivery: async () => nothing, sendCourier: async () => toSam, sendOutside: async () => toTaxi, ...over }
  }

  it('ignores a delivery response that arrives after a newer load', async () => {
    setActivePinia(createPinia())
    const store = useOrderSendStore()
    let releaseOld: (value: SendState) => void = () => undefined
    const old = store.load('o1', fakeApi({ delivery: () => new Promise<SendState>((resolve) => { releaseOld = resolve }) }))
    await store.load('o2', fakeApi({ delivery: async () => toSam }))
    releaseOld(toTaxi)
    await old
    expect(store.orderId).toBe('o2')
    expect(store.delivery?.courier_name).toBe('Sam')
  })

  it('sends one request at a time', async () => {
    setActivePinia(createPinia())
    const store = useOrderSendStore()
    await store.load('o1', fakeApi())
    const sendCourier = vi.fn(async () => toSam)
    const client = fakeApi({ sendCourier })
    const [first, second] = await Promise.all([store.sendCourier('c1', client), store.sendCourier('c2', client)])
    expect([first, second]).toEqual([true, false])
    expect(sendCourier).toHaveBeenCalledTimes(1)
    expect(store.pending).toBeNull()
  })

  it('keeps nothing of the previous user after a session reset', async () => {
    setActivePinia(createPinia())
    const store = useOrderSendStore()
    await store.load('o1', fakeApi({ delivery: async () => toTaxi }))
    await store.loadCouriers(fakeApi())
    store.resetForSession()
    expect(store.orderId).toBeNull()
    expect(store.delivery).toBeNull()
    expect(store.couriers).toEqual([])
  })
})

describe('one way into the checklist', () => {
  it('maps the order status to the pick list or the send page', () => {
    expect(checklistEntry('confirmed', 'o1')?.path).toBe('/staff/picking/o1')
    expect(checklistEntry('picking', 'o1')?.path).toBe('/staff/picking/o1')
    expect(checklistEntry('packed', 'o1')?.path).toBe('/staff/picking/o1/slip')
    for (const status of ['awaiting_customer', 'out_for_delivery', 'delivered', 'cancelled', 'delivery_failed']) expect(checklistEntry(status, 'o1')).toBeNull()
  })

  const detail = (status: string) => ({
    id: 'o1', number: 101, status, placed_at: '2026-11-19T05:30:00Z', source: 'catalog', customer: { id: 'c1', name: 'Ali', phone: '+998 90 123 45 67' },
    substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
    address: { lat: null, lng: null, landmark: 'Bozor', street: null, house: null, phone: null, label: null },
    delivery_zone_id: null, delivery_zone_name: null, subtotal: 50000, delivery_fee: 0, total: 50000, note: null, items: [],
    events: [{ id: 'e1', at: '2026-11-19T05:30:00Z', from: null, to: 'confirmed', event: 'place', actor: null, note: null }],
    allowed_events: [], payments: [], delivery: null, amount_paid: 0, amount_due: 50000
  })
  async function mountOrder(status: string, roles: string[]) {
    stub((url) => (url === '/api/admin/orders/o1' ? json(detail(status)) : undefined))
    return (await mountAt(OrderPage, '/admin/orders/o1', roles, { orderId: 'o1' })).wrapper
  }

  it('shows the pick list button on the admin order page for confirmed and picking orders', async () => {
    for (const status of ['confirmed', 'picking']) {
      const wrapper = await mountOrder(status, ['operator'])
      const link = wrapper.get('[data-test="order-actions"] [data-test="open-pick-list"]')
      expect(link.text()).toContain('Yigʻish roʻyxatini ochish')
      expect(link.attributes('href')).toBe('/staff/picking/o1')
      expect(wrapper.find('[data-test="open-send"]').exists()).toBe(false)
    }
  })

  it('shows the send button on the admin order page for packed orders', async () => {
    const wrapper = await mountOrder('packed', ['admin'])
    const link = wrapper.get('[data-test="order-actions"] [data-test="open-send"]')
    expect(link.text()).toContain('Joʻnatish')
    expect(link.attributes('href')).toBe('/staff/picking/o1/slip?from=operations')
    expect(wrapper.find('[data-test="open-pick-list"]').exists()).toBe(false)
  })

  it('hides both buttons on the admin order page for other statuses and for roles that do not pick', async () => {
    const delivered = await mountOrder('delivered', ['admin'])
    expect(delivered.find('[data-test="open-pick-list"]').exists()).toBe(false)
    expect(delivered.find('[data-test="open-send"]').exists()).toBe(false)
    const cashier = await mountOrder('confirmed', ['cashier'])
    expect(cashier.find('[data-test="open-pick-list"]').exists()).toBe(false)
    const cashierPacked = await mountOrder('packed', ['cashier'])
    expect(cashierPacked.find('[data-test="open-send"]').exists()).toBe(false)
  })

  const card = (over: Partial<BoardCard> = {}): BoardCard => ({
    id: 'o1', number: 1042, status: 'confirmed', placed_at: '2026-11-19T05:00:00Z', status_since: '2026-11-19T05:07:00Z', age_minutes: 12, status_minutes: 5,
    customer: { first_name: 'Zara', phone: '+998 90 123 45 67' }, landmark: 'Bozor yonida', total: 68000, payment_method: 'cash', amount_due: 68000,
    payment_status: 'unpaid', picker: null, courier: null, pending_requests: 0, flags: [], ...over
  })
  async function mountCard(status: BoardCard['status'], roles: string[]) {
    stub(() => undefined)
    return mountAt(OperationsCard, '/staff/operations', roles, { card: card({ status }), fresh: false })
  }

  it('shows the pick list button on the board card and does not open the drawer when it is tapped', async () => {
    for (const status of ['confirmed', 'picking'] as const) {
      const { wrapper, router } = await mountCard(status, ['operator'])
      const link = wrapper.get('.ops-card__buttons [data-test="open-pick-list"]')
      expect(link.text()).toContain('Yigʻish roʻyxatini ochish')
      expect(link.attributes('href')).toBe('/staff/picking/o1')
      await link.trigger('click')
      await flushPromises()
      expect(wrapper.emitted('open')).toBeUndefined()
      expect(router.currentRoute.value.path).toBe('/staff/picking/o1')
    }
  })

  it('shows the send button on a packed board card and does not open the drawer when it is tapped', async () => {
    const { wrapper, router } = await mountCard('packed', ['picker'])
    const link = wrapper.get('.ops-card__buttons [data-test="open-send"]')
    expect(link.text()).toContain('Joʻnatish')
    expect(link.attributes('href')).toBe('/staff/picking/o1/slip?from=operations')
    await link.trigger('click')
    await flushPromises()
    expect(wrapper.emitted('open')).toBeUndefined()
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking/o1/slip?from=operations')
    await wrapper.get('[data-test="card-landmark"]').trigger('click')
    expect(wrapper.emitted('open')).toEqual([['o1']])
  })

  it('hides the board card buttons for other statuses and for roles that do not pick', async () => {
    const moving = await mountCard('out_for_delivery', ['operator'])
    expect(moving.wrapper.find('[data-test="open-pick-list"]').exists()).toBe(false)
    expect(moving.wrapper.find('[data-test="open-send"]').exists()).toBe(false)
    const cashier = await mountCard('confirmed', ['cashier'])
    expect(cashier.wrapper.find('[data-test="open-pick-list"]').exists()).toBe(false)
    const cashierPacked = await mountCard('packed', ['cashier'])
    expect(cashierPacked.wrapper.find('[data-test="open-send"]').exists()).toBe(false)
  })
})
