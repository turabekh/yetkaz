// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import OrderPage from '../src/ui/customer/orders/OrderPage.vue'
import { messages } from '../src/core/i18n'
import { useBuyAgainStore } from '../src/core/stores/buyAgain'
import type { Order, OrderItem, OrderStatus, OrderTimelineEntry } from '../src/core/api/orders'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const entry = (status: OrderStatus, at: string, reason: string | null = null): OrderTimelineEntry => ({ status, at, reason })

function item(id: string): OrderItem {
  return { product_id: id, name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg', requested_qty: '1.000', unit_price: 5000, line_total: 5000, status: 'pending' }
}

function order(status: OrderStatus, overrides: Partial<Order> = {}): Order {
  return {
    id: 'o1', number: 1010, status, placed_at: '2026-11-19T05:30:00Z', timeline: [entry('confirmed', '2026-11-19T05:30:00Z')], version: '1',
    substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
    address: { lat: '40.78', lng: '72.34', landmark: 'Bazaar', street: null, house: null, phone: '+998901234567', label: null },
    delivery_zone_name: null, subtotal: 10000, delivery_fee: 0, total: 10000, note: null, items: [item('p1'), item('p2')], unread_messages: 0, ...overrides
  }
}

type Call = { url: string; method: string; body: string | null }

function stubServer(current: { order: Order }, options: { storePhone?: string | null; onCancel?: () => Response } = {}) {
  const calls: Call[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    calls.push({ url, method, body: typeof init?.body === 'string' ? init.body : null })
    if (url === '/api/orders/o1/cancel' && method === 'POST') return options.onCancel ? options.onCancel() : json(current.order)
    if (url === '/api/orders/o1') return json(current.order)
    if (url.startsWith('/api/orders/o1/status')) return json({ status: current.order.status, version: current.order.version, changed: false })
    if (url === '/api/checkout/options') return json({ payment_methods: ['cash'], transfer_card: null, min_total: 0, ordering_enabled: true, substitution_policies: ['call_me'], default_address: null, store_phone: options.storePhone ?? null })
    return json({})
  }))
  return calls
}

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' }, ChatThread: true }

async function mountPage(locale = 'uz') {
  setActivePinia(createPinia())
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: empty },
      { path: '/cart', name: 'customer-cart', component: empty },
      { path: '/orders/:id', name: 'customer-order', component: empty }
    ]
  })
  await router.push('/orders/o1')
  const wrapper = mount(OrderPage, { attachTo: document.body, global: { plugins: [createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), router, [Quasar, {}]], stubs } })
  await flushPromises()
  return wrapper
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('order status card', () => {
  it.each([
    ['confirmed', 'Qabul qilindi', 'Buyurtmangiz qabul qilindi. Tez orada yigʻishni boshlaymiz.'],
    ['picking', 'Yigʻilmoqda', 'Mahsulotlaringizni yigʻyapmiz.'],
    ['awaiting_customer', 'Javobingiz kutilmoqda', 'Sizdan javob kutyapmiz — pastdagi savolga javob bering.'],
    ['packed', 'Tayyor', 'Buyurtma tayyor. Kuryerga beriladi.'],
    ['out_for_delivery', 'Yoʻlda', 'Kuryer yoʻlda. Telefoningiz yoningizda boʻlsin.'],
    ['delivered', 'Yetkazildi', 'Buyurtma yetkazildi. Rahmat!'],
    ['delivery_failed', 'Yetkazib boʻlmadi', 'Buyurtmani yetkazib boʻlmadi. Tez orada siz bilan bogʻlanamiz.'],
    ['cancelled', 'Bekor qilindi', 'Buyurtma bekor qilindi.']
  ] as const)('names the %s status and says what happens now', async (status, label, sentence) => {
    stubServer({ order: order(status) })
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="tracking-caption"]').text()).toBe('Buyurtma holati')
    expect(wrapper.get('[data-test="tracking-now-label"]').text()).toBe(label)
    expect(wrapper.get('[data-test="tracking-sentence"]').text()).toBe(sentence)
    wrapper.unmount()
  })

  it.each([
    ['ru', 'Статус заказа', 'Курьер в пути. Держите телефон рядом.'],
    ['en', 'Order status', 'The courier is on the way. Keep your phone nearby.']
  ])('has the caption and sentence in %s', async (locale, caption, sentence) => {
    stubServer({ order: order('out_for_delivery') })
    const wrapper = await mountPage(locale)
    expect(wrapper.get('[data-test="tracking-caption"]').text()).toBe(caption)
    expect(wrapper.get('[data-test="tracking-sentence"]').text()).toBe(sentence)
    wrapper.unmount()
  })

  it('shows every step at once with its state, without a details element or per-step state words in view', async () => {
    const timeline = [entry('confirmed', '2026-11-19T05:30:00Z'), entry('picking', '2026-11-19T05:41:00Z'), entry('packed', '2026-11-19T05:55:00Z')]
    stubServer({ order: order('packed', { timeline }) })
    const wrapper = await mountPage()
    expect(wrapper.find('details').exists()).toBe(false)
    expect(wrapper.find('summary').exists()).toBe(false)
    const steps = wrapper.findAll('[data-test="tracking-step"]')
    expect(steps.map((step) => step.attributes('data-state'))).toEqual(['done', 'done', 'current', 'upcoming', 'upcoming'])
    expect(steps.map((step) => step.attributes('aria-current'))).toEqual([undefined, undefined, 'step', undefined, undefined])
    expect(steps.map((step) => step.get('[data-test="tracking-state"]').text())).toEqual(['Bajarildi', 'Bajarildi', 'Hozir', 'Keyingi', 'Keyingi'])
    expect(steps.every((step) => step.get('[data-test="tracking-state"]').classes().includes('tracking__sr'))).toBe(true)
    expect(steps[0]!.get('[data-test="tracking-time"]').text()).toContain('10:30')
    expect(steps[2]!.get('[data-test="tracking-time"]').text()).toContain('10:55')
    expect(steps[3]!.find('[data-test="tracking-time"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="tracking-now-chip"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('marks the current step with the word hozir when it has no time yet', async () => {
    stubServer({ order: order('picking') })
    const wrapper = await mountPage()
    const steps = wrapper.findAll('[data-test="tracking-step"]')
    expect(steps[1]!.attributes('data-state')).toBe('current')
    expect(steps[1]!.find('[data-test="tracking-time"]').exists()).toBe(false)
    expect(steps[1]!.get('[data-test="tracking-now-chip"]').text()).toBe('hozir')
    expect(steps[2]!.find('[data-test="tracking-now-chip"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('keeps the cancel reason in the card of a cancelled order', async () => {
    const timeline = [entry('confirmed', '2026-11-19T05:30:00Z'), entry('cancelled', '2026-11-19T05:50:00Z', 'Mahsulot tugadi')]
    stubServer({ order: order('cancelled', { timeline }) })
    const wrapper = await mountPage()
    const special = wrapper.get('[data-test="tracking-special"]')
    expect(special.attributes('data-state')).toBe('cancelled')
    expect(special.get('[data-test="tracking-reason"]').text()).toBe('Sabab: Mahsulot tugadi')
    expect(wrapper.findAll('[data-test="tracking-step"]').map((step) => step.attributes('data-state'))).toEqual(['done', 'upcoming', 'upcoming', 'upcoming', 'upcoming'])
    wrapper.unmount()
  })
})

describe('order page header', () => {
  it('shows the number with one line of date, item count and total, and no separate received banner', async () => {
    stubServer({ order: order('confirmed') })
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="order-number"]').text()).toBe('Buyurtma №1010')
    const summary = wrapper.get('[data-test="order-summary"]').text()
    expect(summary).toContain('19-')
    expect(summary).toContain('10:30')
    expect(summary).toContain(' · 2 ta mahsulot · 10 000 soʻm')
    expect(wrapper.find('[data-test="order-placed"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('offers the call icon only when the store has a phone', async () => {
    stubServer({ order: order('picking') }, { storePhone: '+998 90 111 22 33' })
    let wrapper = await mountPage()
    const call = wrapper.get('[data-test="order-call"]')
    expect(call.attributes('href')).toBe('tel:+998901112233')
    expect(call.attributes('aria-label')).toBe('Doʻkonga qoʻngʻiroq qilish')
    wrapper.unmount()
    stubServer({ order: order('picking') }, { storePhone: null })
    wrapper = await mountPage()
    expect(wrapper.find('[data-test="order-call"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('shows the address and the payment method as two rows', async () => {
    stubServer({ order: order('picking') })
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="order-address"]').text()).toContain('Bazaar · +998901234567')
    expect(wrapper.get('[data-test="order-payment-method"]').text()).toBe('Naqd pul')
    wrapper.unmount()
  })
})

describe('order chat button', () => {
  it('is a floating button named by its label that opens the chat, shows the unread badge and takes focus back', async () => {
    stubServer({ order: order('picking', { unread_messages: 3 }) })
    const wrapper = await mountPage()
    const fab = wrapper.get('[data-test="order-chat-open"]')
    expect(fab.element.tagName).toBe('BUTTON')
    expect(fab.classes()).toContain('order__fab')
    expect(fab.attributes('aria-label')).toBe('Doʻkon bilan yozishish')
    const badge = wrapper.get('[data-test="order-chat-unread"]')
    expect(badge.text()).toBe('3')
    expect(badge.attributes('aria-label')).toBe('3 ta yangi xabar')
    expect(wrapper.find('[data-test="order-contact"]').exists()).toBe(false)
    await fab.trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="order-chat"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="order-chat-unread"]').exists()).toBe(false)
    await wrapper.get('[data-test="order-chat-close"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="order-chat"]').exists()).toBe(false)
    expect(document.activeElement).toBe(fab.element)
    wrapper.unmount()
  })
})

describe('order page reorder and cancel', () => {
  it.each(['delivered', 'cancelled'] as const)('makes reorder the primary button under the status card when %s', async (status) => {
    stubServer({ order: order(status) })
    const wrapper = await mountPage()
    const primary = wrapper.get('[data-test="order-reorder-primary"] [data-test="reorder-button"]')
    expect(primary.text()).toContain('Qayta buyurtma berish')
    expect(primary.classes()).toContain('app-button--primary')
    expect(primary.classes()).toContain('app-button--block')
    expect(wrapper.get('[data-test="order-tracking"]').element.nextElementSibling).toBe(wrapper.get('[data-test="order-reorder-primary"]').element)
    expect(wrapper.find('[data-test="order-footer"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="reorder-button"]')).toHaveLength(1)
    wrapper.unmount()
  })

  it.each(['confirmed', 'picking', 'out_for_delivery', 'delivery_failed'] as const)('keeps reorder a quiet link in the footer while %s', async (status) => {
    stubServer({ order: order(status) })
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="order-reorder-primary"]').exists()).toBe(false)
    const quiet = wrapper.get('[data-test="order-footer"] [data-test="reorder-button"]')
    expect(quiet.text()).toContain('Qayta buyurtma berish')
    expect(quiet.classes()).toContain('app-button--quiet')
    expect(wrapper.findAll('[data-test="reorder-button"]')).toHaveLength(1)
    const footer = wrapper.get('[data-test="order-footer"]').element
    const payment = wrapper.get('[data-test="order-payment"]').element
    expect(payment.compareDocumentPosition(footer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    wrapper.unmount()
  })

  it('sends the reorder once from the quiet footer link', async () => {
    stubServer({ order: order('picking') })
    const wrapper = await mountPage()
    const reorder = vi.spyOn(useBuyAgainStore(), 'reorder').mockResolvedValue(true)
    await wrapper.get('[data-test="order-footer"] [data-test="reorder-button"]').trigger('click')
    await flushPromises()
    expect(reorder.mock.calls.map(([orderId]) => orderId)).toEqual(['o1'])
    wrapper.unmount()
  })

  it('shows cancel as a quiet footer button, asks to confirm and calls the API once on yes', async () => {
    const current = { order: order('confirmed') }
    const calls = stubServer(current, {
      onCancel: () => {
        current.order = order('cancelled', { timeline: [entry('confirmed', '2026-11-19T05:30:00Z'), entry('cancelled', '2026-11-19T05:40:00Z')] })
        return json(current.order)
      }
    })
    const wrapper = await mountPage()
    const open = wrapper.get('[data-test="order-footer"] [data-test="cancel-open"]')
    expect(open.text()).toBe('Buyurtmani bekor qilish')
    expect(open.classes()).toContain('app-button--quiet')
    expect(open.classes()).not.toContain('app-button--danger')
    expect(calls.some((call) => call.url === '/api/orders/o1/cancel')).toBe(false)
    await open.trigger('click')
    await flushPromises()
    expect(wrapper.get('#cancel-title').text()).toBe('Buyurtmani bekor qilasizmi?')
    expect(calls.some((call) => call.url === '/api/orders/o1/cancel')).toBe(false)
    await wrapper.get('[data-test="cancel-yes"]').trigger('click')
    await flushPromises()
    expect(calls.filter((call) => call.url === '/api/orders/o1/cancel' && call.method === 'POST')).toHaveLength(1)
    expect(wrapper.find('[data-test="cancel-open"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="tracking-now-label"]').text()).toBe('Bekor qilindi')
    expect(wrapper.get('[data-test="order-reorder-primary"] [data-test="reorder-button"]').classes()).toContain('app-button--primary')
    wrapper.unmount()
  })

  it('closes the confirm on no without calling the API and keeps the order', async () => {
    const calls = stubServer({ order: order('confirmed') })
    const wrapper = await mountPage()
    await wrapper.get('[data-test="cancel-open"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="cancel-no"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="cancel-sheet"]').exists()).toBe(false)
    expect(calls.some((call) => call.url === '/api/orders/o1/cancel')).toBe(false)
    expect(wrapper.get('[data-test="tracking-now-label"]').text()).toBe('Qabul qilindi')
    wrapper.unmount()
  })

  it('puts the questions for the customer right under the status card, above the items', async () => {
    const asked: OrderItem = { ...item('p1'), id: 'i1', weight_approval: 'pending', request: { id: 'r1', kind: 'overweight', proposed_qty: '1.200', proposed_line_total: 6000 } }
    stubServer({ order: order('awaiting_customer', { items: [asked, item('p2')] }) })
    const wrapper = await mountPage()
    const approval = wrapper.get('[data-test="order-approval"]').element
    expect(wrapper.get('[data-test="order-tracking"]').element.nextElementSibling).toBe(approval)
    expect(approval.compareDocumentPosition(wrapper.get('[data-test="order-items"]').element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    wrapper.unmount()
  })
})
