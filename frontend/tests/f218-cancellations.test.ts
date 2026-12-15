// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import OrderPage from '../src/ui/customer/orders/OrderPage.vue'
import AdminOrderPage from '../src/ui/admin/orders/OrderPage.vue'
import { messages } from '../src/core/i18n'
import { useOrdersStore } from '../src/core/stores/orders'
import { useSessionStore } from '../src/core/stores/session'
import { useCheckoutStore } from '../src/core/stores/checkout'
import { cancelReasonValid, customerCanCancel } from '../src/core/domain/orderCancel'
import type { Order, OrderStatus, OrderTimelineEntry, OrdersApi } from '../src/core/api/orders'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function order(status: OrderStatus, reason: string | null = null): Order {
  const timeline: OrderTimelineEntry[] = [{ status: 'confirmed', at: '2026-11-19T05:30:00Z', reason: null }]
  if (status === 'cancelled') timeline.push({ status: 'cancelled', at: '2026-11-19T05:40:00Z', reason })
  return {
    id: 'o1', number: 101, status, placed_at: '2026-11-19T05:30:00Z', timeline, version: String(timeline.length),
    substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
    address: { lat: '40.78', lng: '72.34', landmark: 'Bazaar', street: null, house: null, phone: '+998901234567', label: null },
    delivery_zone_name: null, subtotal: 10000, delivery_fee: 0, total: 10000, note: null, items: []
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }

async function mountCustomer(locale = 'uz') {
  setActivePinia(createPinia())
  const empty = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: empty }, { path: '/orders/:id', name: 'customer-order', component: empty }] })
  await router.push('/orders/o1')
  const wrapper = mount(OrderPage, { attachTo: document.body, global: { plugins: [createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), router, [Quasar, {}]], stubs } })
  await flushPromises()
  return wrapper
}

type Call = { url: string; method: string; body: string | null }

function stubCustomer(current: { order: Order }, onCancel: (body: string | null) => Response) {
  const calls: Call[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body = typeof init?.body === 'string' ? init.body : null
    calls.push({ url, method, body })
    if (url === '/api/orders/o1/cancel' && method === 'POST') return onCancel(body)
    if (url === '/api/orders/o1') return json(current.order)
    if (url.startsWith('/api/orders/o1/status')) return json({ status: current.order.status, version: current.order.version, changed: false })
    return json({})
  }))
  return calls
}

describe('F-218 customer cancel', () => {
  it.each(['picking', 'awaiting_customer', 'packed', 'out_for_delivery', 'delivered', 'cancelled'] as OrderStatus[])('hides the cancel button while %s', async (status) => {
    const current = { order: order(status) }
    stubCustomer(current, () => json(current.order))
    const wrapper = await mountCustomer()
    expect(wrapper.find('[data-test="order-number"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="cancel-open"]').exists()).toBe(false)
  })

  it('shows the cancel button on a confirmed order and opens an accessible sheet', async () => {
    const current = { order: order('confirmed') }
    stubCustomer(current, () => json(current.order))
    const wrapper = await mountCustomer()
    const open = wrapper.get('[data-test="cancel-open"]')
    expect(open.text()).toBe('Buyurtmani bekor qilish')
    await open.trigger('click')
    await flushPromises()
    const sheet = wrapper.get('[data-test="cancel-sheet"]')
    expect(sheet.attributes('role')).toBe('dialog')
    expect(sheet.attributes('aria-modal')).toBe('true')
    expect(wrapper.get('#cancel-title').text()).toBe('Buyurtmani bekor qilasizmi?')
    expect(document.activeElement).toBe(wrapper.get('[data-test="cancel-reason"]').element)
    expect(wrapper.get('[data-test="cancel-yes"]').text()).toBe('Ha, bekor qilaman')
    expect(wrapper.get('[data-test="cancel-no"]').text()).toBe('Yoʻq')
    await sheet.trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(wrapper.find('[data-test="cancel-sheet"]').exists()).toBe(false)
  })

  it('cancels with a reason and then shows the cancelled state with that reason', async () => {
    const current = { order: order('confirmed') }
    const calls = stubCustomer(current, (body) => {
      current.order = order('cancelled', 'Fikrim oʻzgardi')
      expect(body).toBe(JSON.stringify({ reason: 'Fikrim oʻzgardi' }))
      return json(current.order)
    })
    const wrapper = await mountCustomer()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await wrapper.get('[data-test="cancel-reason"]').setValue('  Fikrim oʻzgardi ')
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    expect(calls.filter((call) => call.method === 'POST')).toHaveLength(1)
    expect(wrapper.find('[data-test="cancel-sheet"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="cancel-open"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="tracking-special"]').attributes('data-state')).toBe('cancelled')
    expect(wrapper.get('[data-test="tracking-reason"]').text()).toBe('Sabab: Fikrim oʻzgardi')
    expect(wrapper.get('[data-test="cancel-done"]').text()).toBe('Buyurtma bekor qilindi.')
  })

  it('sends no reason when the box is left empty', async () => {
    const current = { order: order('confirmed') }
    const calls = stubCustomer(current, () => {
      current.order = order('cancelled')
      return json(current.order)
    })
    const wrapper = await mountCustomer()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toBe('{}')
  })

  it('shows the call-the-store message when the order is already being picked, and refreshes', async () => {
    const current = { order: order('confirmed') }
    stubCustomer(current, () => {
      current.order = order('picking')
      return json({ code: 'order.cannot_cancel', message: 'x', fields: { status: 'picking' } }, 409)
    })
    const wrapper = await mountCustomer()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="cancel-error"]').text()).toBe('Buyurtma allaqachon yigʻilmoqda. Bekor qilish uchun doʻkonga qoʻngʻiroq qiling.')
    expect(wrapper.find('[data-test="cancel-open"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="cancel-done"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="tracking-now-label"]').text()).toContain('Yigʻilmoqda')
  })

  it('shows the Russian refusal text', async () => {
    const current = { order: order('confirmed') }
    stubCustomer(current, () => json({ code: 'order.cannot_cancel', message: 'x', fields: { status: 'picking' } }, 409))
    const wrapper = await mountCustomer('ru')
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="cancel-error"]').text()).toBe('Заказ уже собирают. Чтобы отменить, позвоните в магазин.')
  })

  it('blocks a reason longer than 300 characters and sends nothing', async () => {
    const current = { order: order('confirmed') }
    const calls = stubCustomer(current, () => json(current.order))
    const wrapper = await mountCustomer()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await wrapper.get('[data-test="cancel-reason"]').setValue('a'.repeat(301))
    expect(wrapper.get('[data-test="cancel-yes"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="cancel-reason-error"]').text()).toBe('Sabab 300 belgidan oshmasin.')
    expect(wrapper.get('[data-test="cancel-count"]').text()).toBe('301 / 300')
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    expect(calls.some((call) => call.method === 'POST')).toBe(false)
    await wrapper.get('[data-test="cancel-reason"]').setValue('a'.repeat(300))
    expect(wrapper.get('[data-test="cancel-yes"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('[data-test="cancel-reason-error"]').exists()).toBe(false)
  })
})

describe('F-218 cancel store and rules', () => {
  it('allows customer cancel only from confirmed and limits the reason to 300', () => {
    expect(customerCanCancel('confirmed')).toBe(true)
    expect(customerCanCancel('picking')).toBe(false)
    expect(cancelReasonValid('a'.repeat(300))).toBe(true)
    expect(cancelReasonValid('a'.repeat(301))).toBe(false)
  })

  it('ignores a cancel response that arrives after a newer load', async () => {
    setActivePinia(createPinia())
    const store = useOrdersStore()
    store.remember(order('confirmed'))
    let release: (value: Order) => void = () => {}
    const client = {
      cancel: vi.fn(() => new Promise<Order>((resolve) => { release = resolve })),
      get: vi.fn(async () => order('picking'))
    } as unknown as OrdersApi
    const pending = store.cancel('', client)
    store.remember(order('picking'))
    release(order('cancelled'))
    expect(await pending).toBe(true)
    expect(store.current?.status).toBe('picking')
    expect(store.cancelling).toBe(false)
  })

  it('clears the cancel state on session reset', async () => {
    setActivePinia(createPinia())
    const store = useOrdersStore()
    store.remember(order('confirmed'))
    const client = { cancel: vi.fn(async () => { throw new Error('x') }), get: vi.fn(async () => order('confirmed')) } as unknown as OrdersApi
    expect(await store.cancel('', client)).toBe(false)
    expect(store.cancelError).not.toBeNull()
    store.resetForSession()
    expect(store.cancelError).toBeNull()
    expect(store.current).toBeNull()
  })
})

function adminDetail(overrides: Record<string, unknown>) {
  return {
    id: 'o1', number: 101, status: 'cancelled', placed_at: '2026-11-19T05:30:00Z', source: 'catalog', customer: { id: 'c1', name: 'Ali', phone: '+998901234567' },
    substitution_policy: 'call_me', payment_method: 'transfer', payment_status: 'paid',
    address: { lat: null, lng: null, landmark: 'Bazaar', street: null, house: null, phone: '+998901234567', label: null },
    delivery_zone_id: null, delivery_zone_name: null, subtotal: 52000, delivery_fee: 0, total: 52000, note: null,
    items: [
      { id: 'i1', product_id: 'p1', name_uz: 'Olma', name_ru: 'Яблоки', unit: 'kg', requested_qty: '2.000', picked_qty: '2.000', returned_qty: '2.000', unit_price: 20000, line_total: 40000, status: 'picked' },
      { id: 'i2', product_id: 'p2', name_uz: 'Non', name_ru: 'Хлеб', unit: 'pcs', requested_qty: '3.000', picked_qty: null, returned_qty: '0.000', unit_price: 4000, line_total: 12000, status: 'pending' }
    ],
    events: [], allowed_events: [],
    cancelled_at: '2026-11-19T06:00:00Z', cancel_reason: 'Mijoz rad etdi', refund_due: 52000,
    ...overrides
  }
}

async function mountAdmin(detail: unknown) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => (url === '/api/admin/orders/o1' ? json(detail) : json({ items: [] }))))
  setActivePinia(createPinia())
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/admin/orders/:id', name: 'admin-order', component: { template: '<div />' } }, { path: '/admin/orders', name: 'admin-orders', component: { template: '<div />' } }, { path: '/staff/pick/:id/slip', name: 'staff-pick-slip', component: { template: '<div />' } }] })
  await router.push('/admin/orders/o1')
  const wrapper = mount(AdminOrderPage, { attachTo: document.body, global: { plugins: [createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), router, [Quasar, {}]], stubs } })
  await flushPromises()
  return wrapper
}

describe('F-218 admin cancelled order', () => {
  it('shows returned quantity per line, the reason, the time and the refund notice', async () => {
    const wrapper = await mountAdmin(adminDetail({}))
    const returned = wrapper.findAll('[data-test="item-returned"]')
    expect(returned).toHaveLength(1)
    expect(returned[0]?.text()).toBe('Qaytarildi: 2 kg')
    expect(wrapper.get('[data-test="order-cancel-reason"]').text()).toBe('Sabab: Mijoz rad etdi')
    expect(wrapper.get('[data-test="order-cancelled-at"]').text()).toContain('Vaqt:')
    const refund = wrapper.get('[data-test="order-refund-due"]')
    expect(refund.attributes('role')).toBe('status')
    expect(wrapper.get('[data-test="order-refund-text"]').text()).toBe('Mijozga qaytarish kerak: 52 000 soʻm')
  })

  it('hides the refund notice when nothing is due and says when no reason was given', async () => {
    const wrapper = await mountAdmin(adminDetail({ refund_due: 0, cancel_reason: null, payment_status: 'unpaid' }))
    expect(wrapper.find('[data-test="order-refund-due"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="order-cancel-reason"]').text()).toBe('Sabab koʻrsatilmagan')
  })

  it('shows no cancel panel on an order that is not cancelled', async () => {
    const wrapper = await mountAdmin(adminDetail({ status: 'picking', refund_due: 0, cancelled_at: null, cancel_reason: null, items: [] }))
    expect(wrapper.find('[data-test="order-cancel-info"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="item-returned"]').exists()).toBe(false)
  })
})

function stubWithOptions(current: { order: Order }, onCancel: () => Response, options: () => Promise<Response>) {
  const calls: Call[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    calls.push({ url, method, body: null })
    if (url === '/api/orders/o1/cancel' && method === 'POST') return onCancel()
    if (url === '/api/orders/o1') return json(current.order)
    if (url === '/api/checkout/options') return options()
    if (url.startsWith('/api/orders/o1/status')) return json({ status: current.order.status, version: current.order.version, changed: false })
    return json({})
  }))
  return calls
}

const refused = () => json({ code: 'order.cannot_cancel', message: 'x', fields: { status: 'picking' } }, 409)

describe('F-218 customer cancel follow-ups', () => {
  it('shows the store phone as a tel link under the refusal and loads options once', async () => {
    const current = { order: order('confirmed') }
    const calls = stubWithOptions(current, refused, async () => json({ payment_methods: ['cash'], transfer_card: null, min_total: 0, ordering_enabled: true, substitution_policies: [], default_address: null, store_phone: '+998 90 111 22 33' }))
    const wrapper = await mountCustomer()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    const call = wrapper.get('[data-test="cancel-call"]')
    expect(call.attributes('href')).toBe('tel:+998901112233')
    expect(call.text()).toBe('Doʻkonga qoʻngʻiroq: +998 90 111 22 33')
    expect(calls.filter((entry) => entry.url === '/api/checkout/options')).toHaveLength(1)
    expect(document.activeElement).toBe(wrapper.get('[data-test="cancel-error"]').element)
  })

  it('shows no tel link when the store has no phone', async () => {
    const current = { order: order('confirmed') }
    stubWithOptions(current, refused, async () => json({ payment_methods: ['cash'], transfer_card: null, min_total: 0, ordering_enabled: true, substitution_policies: [], default_address: null, store_phone: null }))
    const wrapper = await mountCustomer()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="cancel-error-text"]').text()).toBe('Buyurtma allaqachon yigʻilmoqda. Bekor qilish uchun doʻkonga qoʻngʻiroq qiling.')
    expect(wrapper.find('[data-test="cancel-call"]').exists()).toBe(false)
  })

  it('ignores an options response that arrives after a newer load', async () => {
    setActivePinia(createPinia())
    const checkout = useCheckoutStore()
    let release: (value: unknown) => void = () => {}
    const base = { payment_methods: ['cash'], transfer_card: null, min_total: 0, ordering_enabled: true, substitution_policies: [], default_address: null }
    const slow = { options: vi.fn(() => new Promise((resolve) => { release = resolve })) } as unknown as OrdersApi
    const fast = { options: vi.fn(async () => ({ ...base, store_phone: '+998902222222' })) } as unknown as OrdersApi
    const first = checkout.load(slow)
    await checkout.load(fast)
    release({ ...base, store_phone: '+998901111111' })
    await first
    expect(checkout.options?.store_phone).toBe('+998902222222')
  })

  it('moves focus to the done message after cancelling', async () => {
    const current = { order: order('confirmed') }
    stubWithOptions(current, () => {
      current.order = order('cancelled')
      return json(current.order)
    }, async () => json({}))
    const wrapper = await mountCustomer()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.get('[data-test="cancel-done"]').element)
  })

  it('traps Tab inside the open sheet', async () => {
    const current = { order: order('confirmed') }
    stubWithOptions(current, refused, async () => json({}))
    const wrapper = await mountCustomer()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await flushPromises()
    const reason = wrapper.get('[data-test="cancel-reason"]').element as HTMLElement
    const yes = wrapper.get('[data-test="cancel-yes"]').element as HTMLElement
    yes.focus()
    await wrapper.get('[data-test="cancel-sheet"]').trigger('keydown', { key: 'Tab' })
    expect(document.activeElement).toBe(reason)
    await wrapper.get('[data-test="cancel-sheet"]').trigger('keydown', { key: 'Tab', shiftKey: true })
    expect(document.activeElement).toBe(yes)
  })

  it('hides the cancel bar while impersonating', async () => {
    const current = { order: order('confirmed') }
    stubWithOptions(current, refused, async () => json({}))
    const wrapper = await mountCustomer()
    expect(wrapper.find('[data-test="cancel-open"]').exists()).toBe(true)
    const session = useSessionStore()
    session.$patch({ status: 'signed_in', me: { id: 'u1', store_id: 's1', username: null, roles: ['customer'], impersonator: { id: 'a1', name: 'Zara' } } as never })
    await flushPromises()
    expect(wrapper.find('[data-test="cancel-open"]').exists()).toBe(false)
  })

  it('uses plain wording in the sheet hint', () => {
    expect(messages.uz.orders.cancel.hint).not.toContain('boʻshatiladi')
    expect(messages.uz.orders.cancel.hint).toBe('Buyurtma hali yigʻilmagan. Uni hozir bekor qilishingiz mumkin.')
  })
})

type AdminCall = { url: string; method: string; body: string | null }

function stubAdmin(state: { detail: Record<string, unknown> }, onRefund: (body: string | null) => Response) {
  const calls: AdminCall[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body = typeof init?.body === 'string' ? init.body : null
    calls.push({ url, method, body })
    if (url === '/api/admin/orders/o1/refund' && method === 'POST') return onRefund(body)
    if (url === '/api/admin/orders/o1') return json(state.detail)
    return json({ items: [] })
  }))
  return calls
}

async function mountAdminWith(state: { detail: Record<string, unknown> }, onRefund: (body: string | null) => Response) {
  const calls = stubAdmin(state, onRefund)
  setActivePinia(createPinia())
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/admin/orders/:id', name: 'admin-order', component: { template: '<div />' } }, { path: '/admin/orders', name: 'admin-orders', component: { template: '<div />' } }, { path: '/staff/pick/:id/slip', name: 'staff-pick-slip', component: { template: '<div />' } }] })
  await router.push('/admin/orders/o1')
  const wrapper = mount(AdminOrderPage, { attachTo: document.body, global: { plugins: [createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), router, [Quasar, {}]], stubs } })
  await flushPromises()
  return { wrapper, calls }
}

const paidTransfer = { id: 'pay1', order_id: 'o1', method: 'transfer', kind: 'payment', amount: 52000, status: 'received', received_at: '2026-11-19T05:35:00Z', received_by: { id: 'a1', name: 'Sam' }, delivery_id: null, note: null, voided_at: null, void_reason: null }
const refundRow = { ...paidTransfer, id: 'ref1', kind: 'refund', method: 'cash', received_at: '2026-11-19T06:10:00Z' }

describe('F-218 admin refund', () => {
  it('prefills the amount with refund_due, posts the refund, refreshes and shows the refund row', async () => {
    const state = { detail: adminDetail({ payments: [paidTransfer], amount_paid: 52000, amount_due: 0 }) }
    const { wrapper, calls } = await mountAdminWith(state, (body) => {
      state.detail = adminDetail({ refund_due: 0, payments: [paidTransfer, refundRow], amount_paid: 0, amount_due: 0 })
      return json({ ...refundRow, note: JSON.parse(body ?? '{}').note }, 201)
    })
    expect((wrapper.get('[data-test="refund-amount"]').element as HTMLInputElement).value).toBe('52000')
    await wrapper.get('[data-test="refund-note"]').setValue('Naqd berildi')
    await wrapper.get('[data-test="refund-submit"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toBe(JSON.stringify({ amount: 52000, method: 'cash', note: 'Naqd berildi' }))
    expect(calls.filter((call) => call.url === '/api/admin/orders/o1' && call.method === 'GET')).toHaveLength(2)
    expect(wrapper.find('[data-test="order-refund-due"]').exists()).toBe(false)
    const row = wrapper.get('[data-test="payment-ref1"]')
    expect(row.get('[data-test="payment-kind"]').text()).toContain('Qaytarildi')
    expect(row.get('[data-test="payment-refund-amount"]').text()).toBe('−52 000 soʻm')
    expect(wrapper.find('[data-test="void-ref1"]').exists()).toBe(false)
  })

  it('sends a partial transfer refund without a note', async () => {
    const state = { detail: adminDetail({}) }
    const { wrapper, calls } = await mountAdminWith(state, () => json(refundRow, 201))
    await wrapper.get('[data-test="refund-amount"]').setValue('20 000')
    await wrapper.get('[data-test="refund-transfer"]').setValue(true)
    await wrapper.get('[data-test="refund-submit"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toBe(JSON.stringify({ amount: 20000, method: 'transfer' }))
  })

  it('offers Click as a refund method and sends it', async () => {
    const state = { detail: adminDetail({}) }
    const { wrapper, calls } = await mountAdminWith(state, () => json(refundRow, 201))
    expect(wrapper.get('[data-test="refund-click"]').element.parentElement?.textContent?.trim()).toBe('Click')
    expect(wrapper.get('[data-test="refund-cash"]').element.parentElement?.textContent?.trim()).toBe('Naqd')
    await wrapper.get('[data-test="refund-click"]').setValue(true)
    await wrapper.get('[data-test="refund-submit"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toBe(JSON.stringify({ amount: 52000, method: 'click' }))
  })

  it.each(['52001', '0', '1.5', 'abc', ''])('blocks the amount %s and sends nothing', async (value) => {
    const state = { detail: adminDetail({}) }
    const { wrapper, calls } = await mountAdminWith(state, () => json(refundRow, 201))
    await wrapper.get('[data-test="refund-amount"]').setValue(value)
    expect(wrapper.get('[data-test="refund-submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="refund-amount-error"]').text()).toBe('Summani butun soʻmda, qaytarilishi kerak boʻlgan summadan oshirmay kiriting.')
    await wrapper.get('[data-test="refund-submit"]').trigger('click')
    await flushPromises()
    expect(calls.some((call) => call.method === 'POST')).toBe(false)
  })

  it.each([
    ['payment.refund_too_large', 'Summa qaytarilishi kerak boʻlgan summadan katta.'],
    ['payment.refund_not_allowed', 'Bu buyurtma uchun qaytarish mumkin emas. Buyurtma yangilandi.']
  ])('translates %s and keeps the refund form', async (code, text) => {
    const state = { detail: adminDetail({}) }
    const { wrapper } = await mountAdminWith(state, () => json({ code, message: 'x', fields: {} }, 409))
    await wrapper.get('[data-test="refund-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="order-action-error"]').text()).toContain(text)
    expect(wrapper.find('[data-test="order-refund-due"]').exists()).toBe(true)
  })

  it('says the status was overridden when an override cancelled the order', async () => {
    const events = [{ id: 'e1', at: '2026-11-19T06:00:00Z', from: 'picking', to: 'cancelled', event: 'override', actor: null, note: 'Xato' }]
    const wrapper = await mountAdmin(adminDetail({ cancel_reason: null, refund_due: 0, events }))
    expect(wrapper.get('[data-test="order-cancel-reason"]').text()).toBe('Bekor qilindi (holat almashtirildi — tarixni koʻring)')
  })
})
