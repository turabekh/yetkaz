// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import PaymentsPage from '../src/ui/admin/payments/PaymentsPage.vue'
import OrderPage from '../src/ui/admin/orders/OrderPage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { usePaymentsStore } from '../src/core/stores/payments'
import { ageOf, differenceLook, storeDay, transferAmountReady } from '../src/core/domain/payments'
import { visibleNav } from '../src/core/domain/adminNav'
import type { AwaitingTransfer, CashReport, CourierCash, PaymentsApi } from '../src/core/api/payments'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const transfer = (overrides: Partial<AwaitingTransfer> = {}): AwaitingTransfer => ({
  order_id: 'o1', number: 1042, placed_at: '2026-11-19T05:00:00Z', status: 'confirmed', total: 68000, amount_paid: 0, amount_due: 68000,
  customer: { id: 'c1', name: 'Zara', phone: '+998 90 123 45 67' }, age_seconds: 7300, ...overrides
})
const line = (overrides: Partial<CourierCash> = {}): CourierCash => ({
  courier: { id: 'k1', name: 'Sam' }, deliveries: 3, expected: 150000, collected: 140000, difference: -10000, handover: null, ...overrides
})
const report = (items: CourierCash[]): CashReport => ({
  day: '2026-11-19', items, totals: { deliveries: 3, expected: 150000, collected: 140000, difference: -10000, received: 0, handed_in: 0 }
})

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response> | undefined
const posts: { url: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []

function stubApi(handler: Handler) {
  posts.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') posts.push({ url, body: init.body ? JSON.parse(String(init.body)) : null })
    return (await handler(url, init)) ?? fail('internal', 500)
  }))
}

async function mountPage(component: unknown, path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles: ['owner'], locale: 'uz', impersonator: null } as unknown as Me
  const empty = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/admin/orders/:id', component: empty }, { path: '/admin/orders', name: 'admin-orders', component: empty }, { path: '/:p(.*)*', component: empty }] })
  await router.push(path)
  const wrapper = mount(component as typeof PaymentsPage, {
    attachTo: document.body,
    global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } } }
  })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('payment rules', () => {
  it('uses the Tashkent day across UTC midnight', () => {
    expect(storeDay(new Date('2026-11-18T19:30:00Z'))).toBe('2026-11-19')
    expect(storeDay(new Date('2026-11-18T18:30:00Z'))).toBe('2026-11-18')
  })
  it.each([[68000, 68000, '', true], [60000, 68000, '', false], [60000, 68000, 'part paid', true], [0, 68000, 'part paid', false], [null, 68000, '', false]])('amount %s of %s with note %s ready %s', (amount, total, note, ready) => {
    expect(transferAmountReady(amount, total, note)).toBe(ready)
  })
  it('labels age and difference with words', () => {
    expect(ageOf(300)).toEqual({ unit: 'minutes', n: 5 })
    expect(ageOf(7300)).toEqual({ unit: 'hours', n: 2 })
    expect(ageOf(90000)).toEqual({ unit: 'days', n: 1 })
    expect(differenceLook(-1).kind).toBe('short')
    expect(differenceLook(0).kind).toBe('even')
    expect(differenceLook(5).kind).toBe('over')
  })
  it('shows the payments entry to owner and admin', () => {
    expect(visibleNav(['owner']).some((item) => item.to === '/admin/payments')).toBe(true)
    expect(visibleNav(['picker']).some((item) => item.to === '/admin/payments')).toBe(false)
  })
})

describe('awaiting transfers tab', () => {
  it('lists transfers with age, total and tel link, and marks one received at the total', async () => {
    let items = [transfer(), transfer({ order_id: 'o2', number: 1043 })]
    stubApi((url, init) => {
      if (url.includes('/payments/transfer') && init?.method === 'POST') {
        items = items.filter((item) => item.order_id !== 'o1')
        return json({ id: 'p1' }, 201)
      }
      if (url.includes('/awaiting-transfers')) return json({ items })
      return undefined
    })
    const wrapper = await mountPage(PaymentsPage, '/admin/payments')
    const row = wrapper.get('[data-test="transfer-o1"]')
    expect(row.text()).toContain('1042')
    expect(row.text()).toContain('68 000')
    expect(row.get('[data-test="transfer-age"]').text()).toContain('2 soat oldin')
    expect(row.get('[data-test="transfer-phone"]').attributes('href')).toBe('tel:+998901234567')
    await row.get('[data-test="transfer-open-o1"]').trigger('click')
    expect((wrapper.get('[data-test="transfer-amount"]').element as HTMLInputElement).value).toBe('68000')
    await wrapper.get('[data-test="transfer-confirm"]').trigger('click')
    await flushPromises()
    expect(posts[0]).toEqual({ url: '/api/admin/orders/o1/payments/transfer', body: { amount: 68000 } })
    expect(wrapper.find('[data-test="transfer-o1"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="transfer-o2"]').exists()).toBe(true)
  })

  it('requires a note when the amount changes and sends both', async () => {
    stubApi((url, init) => {
      if (init?.method === 'POST') return json({ id: 'p1' }, 201)
      if (url.includes('/awaiting-transfers')) return json({ items: [transfer()] })
      return undefined
    })
    const wrapper = await mountPage(PaymentsPage, '/admin/payments')
    await wrapper.get('[data-test="transfer-open-o1"]').trigger('click')
    await wrapper.get('[data-test="transfer-amount"]').setValue('60000')
    expect(wrapper.find('[data-test="transfer-amount-changed"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="transfer-confirm"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="transfer-note"]').setValue('part paid')
    expect(wrapper.get('[data-test="transfer-confirm"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-test="transfer-confirm"]').trigger('click')
    await flushPromises()
    expect(posts[0]?.body).toEqual({ amount: 60000, note: 'part paid' })
  })

  it('keeps the row and shows the translated error when impersonating', async () => {
    stubApi((url, init) => {
      if (init?.method === 'POST') return fail('impersonation.blocked', 403)
      if (url.includes('/awaiting-transfers')) return json({ items: [transfer()] })
      return undefined
    })
    const wrapper = await mountPage(PaymentsPage, '/admin/payments')
    await wrapper.get('[data-test="transfer-open-o1"]').trigger('click')
    await wrapper.get('[data-test="transfer-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="payments-action-error"]').text()).toContain(messages.uz.errors.impersonation.blocked)
    expect(wrapper.find('[data-test="transfer-o1"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="transfer-panel"]').exists()).toBe(true)
  })

  it('shows empty and error states', async () => {
    stubApi((url) => (url.includes('/awaiting-transfers') ? json({ items: [] }) : undefined))
    const empty = await mountPage(PaymentsPage, '/admin/payments')
    expect(empty.find('[data-test="transfers-empty"]').exists()).toBe(true)
    stubApi(() => fail('internal', 500))
    const broken = await mountPage(PaymentsPage, '/admin/payments')
    expect(broken.find('[data-test="transfers-error"]').exists()).toBe(true)
  })
})

describe('courier cash tab', () => {
  it('shows per courier rows with a worded difference, totals, and confirms a handover prefilled with collected', async () => {
    const reports: string[] = []
    let current = line()
    stubApi((url, init) => {
      if (url.includes('/awaiting-transfers')) return json({ items: [] })
      if (url.includes('/cash/report')) {
        reports.push(url)
        return json(report([current]))
      }
      if (url.includes('/cash/handovers') && init?.method === 'POST') {
        current = line({ handover: { id: 'h1', received: 140000, difference: 0, collected_at_confirmation: 140000, stale: false, note: null, confirmed_at: '2026-11-19T12:00:00Z', confirmed_by: { id: 'u1', name: 'Ali' } } })
        return json(current)
      }
      return undefined
    })
    const wrapper = await mountPage(PaymentsPage, '/admin/payments')
    await wrapper.get('[data-test="tab-cash"]').trigger('click')
    await flushPromises()
    expect(reports[0]).toContain(`day=${storeDay(new Date())}`)
    const row = wrapper.get('[data-test="cash-k1"]')
    expect(row.get('[data-test="cash-deliveries"]').text()).toBe('3')
    expect(row.get('[data-test="cash-collected"]').text()).toContain('140 000')
    expect(row.get('[data-test="cash-difference-label"]').text()).toContain(messages.uz.payments.cash.diff.short)
    expect(row.find('[data-test="cash-unconfirmed"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="totals-collected"]').text()).toContain('140 000')
    await row.get('[data-test="handover-open-k1"]').trigger('click')
    expect((wrapper.get('[data-test="handover-received"]').element as HTMLInputElement).value).toBe('140000')
    await wrapper.get('[data-test="handover-confirm"]').trigger('click')
    await flushPromises()
    expect(posts[0]?.body).toEqual({ courier_id: 'k1', day: storeDay(new Date()), received: 140000 })
    expect(wrapper.find('[data-test="cash-confirmed"]').exists()).toBe(true)
  })

  it('leaves the row unconfirmed after a failed handover', async () => {
    stubApi((url, init) => {
      if (url.includes('/awaiting-transfers')) return json({ items: [] })
      if (url.includes('/cash/report')) return json(report([line()]))
      if (init?.method === 'POST') return fail('cash.handover_locked', 409)
      return undefined
    })
    const wrapper = await mountPage(PaymentsPage, '/admin/payments')
    await wrapper.get('[data-test="tab-cash"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="handover-open-k1"]').trigger('click')
    await wrapper.get('[data-test="handover-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="payments-action-error"]').text()).toContain(messages.uz.errors.cash.handover_locked)
    expect(wrapper.find('[data-test="cash-unconfirmed"]').exists()).toBe(true)
  })
})

describe('payments store', () => {
  it('ignores an out-of-order report response', async () => {
    setActivePinia(createPinia())
    const store = usePaymentsStore()
    const resolvers: Record<string, (value: CashReport) => void> = {}
    const client = { cashReport: (day: string) => new Promise<CashReport>((resolve) => { resolvers[day] = resolve }) } as unknown as PaymentsApi
    const first = store.loadReport('2026-11-18', client)
    const second = store.loadReport('2026-11-19', client)
    resolvers['2026-11-19']?.({ ...report([line()]), day: '2026-11-19' })
    await second
    resolvers['2026-11-18']?.({ ...report([]), day: '2026-11-18' })
    await first
    expect(store.report?.day).toBe('2026-11-19')
  })

  it('drops a response that lands after the user signed out', async () => {
    setActivePinia(createPinia())
    const store = usePaymentsStore()
    let resolve: (value: { items: AwaitingTransfer[] }) => void = () => undefined
    const client = { awaiting: () => new Promise((r) => { resolve = r }) } as unknown as PaymentsApi
    const pending = store.loadTransfers(client)
    store.resetForSession()
    resolve({ items: [transfer()] })
    await pending
    expect(store.transfers).toEqual([])
    expect(store.transfersState).toBe('idle')
  })
})

describe('order payments section', () => {
  it('shows a payment and voids it with a reason', async () => {
    let voided = false
    const payment = () => ({ id: 'p1', order_id: 'o1', method: 'transfer', amount: 68000, status: voided ? 'voided' : 'received', received_at: '2026-11-19T06:00:00Z', received_by: { id: 'u1', name: 'Ali' }, delivery_id: null, note: null, voided_at: null, void_reason: voided ? 'wrong order' : null })
    const order = () => ({ id: 'o1', number: 1042, status: 'confirmed', placed_at: '2026-11-19T05:00:00Z', source: 'catalog', customer: { id: 'c1', name: 'Zara', phone: null }, substitution_policy: 'call', payment_method: 'transfer', payment_status: voided ? 'unpaid' : 'paid', address: { lat: null, lng: null, landmark: null, street: null, house: null, phone: null, label: null }, delivery_zone_id: null, delivery_zone_name: null, subtotal: 68000, delivery_fee: 0, total: 68000, note: null, items: [], events: [], allowed_events: [], payments: [payment()] })
    stubApi((url, init) => {
      if (url.includes('/payments/p1/void') && init?.method === 'POST') {
        voided = true
        return json(payment())
      }
      if (url.includes('/admin/couriers')) return json({ items: [] })
      if (url.endsWith('/admin/orders/o1')) return json(order())
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1')
    const section = wrapper.get('[data-test="order-payments"]')
    expect(section.text()).toContain(messages.uz.payments.method.transfer)
    expect(section.text()).toContain('68 000')
    expect(section.get('[data-test="payment-status"]').text()).toContain(messages.uz.payments.status.received)
    await wrapper.get('[data-test="void-p1"]').trigger('click')
    expect(wrapper.get('[data-test="void-confirm"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="void-reason"]').setValue('wrong order')
    await wrapper.get('[data-test="void-confirm"]').trigger('click')
    await flushPromises()
    expect(posts[0]).toEqual({ url: '/api/admin/payments/p1/void', body: { reason: 'wrong order' } })
    expect(wrapper.get('[data-test="payment-status"]').text()).toContain(messages.uz.payments.status.voided)
    expect(wrapper.get('[data-test="payment-void-reason"]').text()).toContain('wrong order')
  })
})

const handover = (overrides: Partial<NonNullable<CourierCash['handover']>> = {}) => ({ id: 'h1', received: 140000, difference: 0, collected_at_confirmation: 140000, stale: false, note: null, confirmed_at: '2026-11-19T12:00:00Z', confirmed_by: { id: 'u1', name: 'Ali' }, ...overrides })

describe('amount due rule', () => {
  it('shows the amount due on a partly paid transfer and sends it', async () => {
    stubApi((url, init) => {
      if (init?.method === 'POST') return json({ id: 'p1' }, 201)
      if (url.includes('/awaiting-transfers')) return json({ items: [transfer({ amount_paid: 20000, amount_due: 48000 })] })
      return undefined
    })
    const wrapper = await mountPage(PaymentsPage, '/admin/payments')
    expect(wrapper.get('[data-test="transfer-due"]').text()).toContain('48 000')
    expect(wrapper.get('[data-test="transfer-paid"]').text()).toContain('20 000')
    await wrapper.get('[data-test="transfer-open-o1"]').trigger('click')
    expect((wrapper.get('[data-test="transfer-amount"]').element as HTMLInputElement).value).toBe('48000')
    await wrapper.get('[data-test="transfer-confirm"]').trigger('click')
    await flushPromises()
    expect(posts[0]?.body).toEqual({ amount: 48000 })
  })

  it('refetches the row on amount_mismatch and shows the new amount due', async () => {
    let due = 68000
    stubApi((url, init) => {
      if (init?.method === 'POST') {
        due = 55000
        return json({ code: 'payment.amount_mismatch', message: 'x', fields: null }, 409)
      }
      if (url.includes('/awaiting-transfers')) return json({ items: [transfer({ amount_due: due })] })
      return undefined
    })
    const wrapper = await mountPage(PaymentsPage, '/admin/payments')
    await wrapper.get('[data-test="transfer-open-o1"]').trigger('click')
    await wrapper.get('[data-test="transfer-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="transfer-due-changed"]').text()).toContain('55 000')
    expect(wrapper.get('[data-test="transfer-due"]').text()).toContain('55 000')
    expect((wrapper.get('[data-test="transfer-amount"]').element as HTMLInputElement).value).toBe('55000')
    expect(wrapper.find('[data-test="payments-action-error"]').exists()).toBe(false)
  })

  it('shows paid, due and overpaid on the order and hides void for cash', async () => {
    const cash = { id: 'p2', order_id: 'o1', method: 'cash', amount: 70000, status: 'received', received_at: '2026-11-19T06:00:00Z', received_by: { id: 'k1', name: 'Sam' }, delivery_id: 'd1', note: null, voided_at: null, void_reason: null }
    const order = { id: 'o1', number: 1042, status: 'delivered', placed_at: '2026-11-19T05:00:00Z', source: 'catalog', customer: { id: 'c1', name: 'Zara', phone: null }, substitution_policy: 'call', payment_method: 'cash', payment_status: 'paid', address: { lat: null, lng: null, landmark: null, street: null, house: null, phone: null, label: null }, delivery_zone_id: null, delivery_zone_name: null, subtotal: 68000, delivery_fee: 0, total: 68000, note: null, items: [], events: [], allowed_events: [], payments: [cash], amount_paid: 70000, amount_due: 0, overpaid: 2000 }
    stubApi((url) => {
      if (url.includes('/admin/couriers')) return json({ items: [] })
      if (url.endsWith('/admin/orders/o1')) return json(order)
      return undefined
    })
    const wrapper = await mountPage(OrderPage, '/admin/orders/o1')
    expect(wrapper.get('[data-test="summary-paid"]').text()).toContain('70 000')
    expect(wrapper.get('[data-test="summary-due"]').text()).toContain('0')
    expect(wrapper.get('[data-test="summary-overpaid"]').text()).toContain('2 000')
    expect(wrapper.find('[data-test="payment-p2"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="void-p2"]').exists()).toBe(false)
  })
})

describe('courier cash handover rules', () => {
  async function cashPage(items: CourierCash[], path = '/admin/payments?tab=cash') {
    stubApi((url, init) => {
      if (url.includes('/awaiting-transfers')) return json({ items: [] })
      if (url.includes('/cash/report')) return json(report(items))
      if (init?.method === 'POST') return json(items[0])
      return undefined
    })
    return mountPage(PaymentsPage, path)
  }

  it('opens the cash tab from the URL and shows a stale handover that can be confirmed again', async () => {
    const wrapper = await cashPage([line({ collected: 150000, handover: handover({ stale: true, difference: -10000 }) })])
    expect(wrapper.find('[data-test="cash-tab"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="cash-stale"]').text()).toContain('Tasdiqdan keyin yana 10 000 soʻm yigʻildi')
    await wrapper.get('[data-test="handover-open-k1"]').trigger('click')
    await wrapper.get('[data-test="handover-received"]').setValue('150000')
    await wrapper.get('[data-test="handover-confirm"]').trigger('click')
    await flushPromises()
    expect(posts[0]?.body).toEqual({ courier_id: 'k1', day: storeDay(new Date()), received: 150000 })
  })

  it('hides the handover button for a past day that is already confirmed', async () => {
    const wrapper = await cashPage([line({ handover: handover() }), line({ courier: { id: 'k2', name: 'Ali' } })])
    await wrapper.get('[data-test="cash-day"]').setValue('2026-01-02')
    await wrapper.get('[data-test="cash-day"]').trigger('change')
    await flushPromises()
    expect(wrapper.find('[data-test="handover-open-k1"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="handover-open-k2"]').exists()).toBe(true)
  })

  it('blocks a note shorter than 5 characters and allows an empty one', async () => {
    const wrapper = await cashPage([line()])
    await wrapper.get('[data-test="handover-open-k1"]').trigger('click')
    await wrapper.get('[data-test="handover-note"]').setValue('abc')
    expect(wrapper.get('[data-test="handover-confirm"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="handover-note"]').setValue('')
    expect(wrapper.get('[data-test="handover-confirm"]').attributes('disabled')).toBeUndefined()
  })

  it('keeps the tab in the URL and clears the action error when switching tabs', async () => {
    stubApi((url, init) => {
      if (init?.method === 'POST') return fail('impersonation.blocked', 403)
      if (url.includes('/awaiting-transfers')) return json({ items: [transfer()] })
      if (url.includes('/cash/report')) return json(report([line()]))
      return undefined
    })
    const wrapper = await mountPage(PaymentsPage, '/admin/payments')
    await wrapper.get('[data-test="transfer-open-o1"]').trigger('click')
    await wrapper.get('[data-test="transfer-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="payments-action-error"]').exists()).toBe(true)
    await wrapper.get('[data-test="tab-cash"]').trigger('click')
    await flushPromises()
    expect(wrapper.vm.$route.query.tab).toBe('cash')
    expect(wrapper.find('[data-test="cash-tab"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="payments-action-error"]').exists()).toBe(false)
  })
})
