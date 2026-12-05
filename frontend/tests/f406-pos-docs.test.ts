// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import PosReturnPage from '../src/ui/staff/pos/PosReturnPage.vue'
import PosReceiptPage from '../src/ui/staff/pos/PosReceiptPage.vue'
import PosShiftReportPage from '../src/ui/staff/pos/PosShiftReportPage.vue'
import PosShiftsPage from '../src/ui/staff/pos/PosShiftsPage.vue'
import { messages } from '../src/core/i18n'
import { buildReturnPayload, parseReturnQty, refundPreview, returnableMilli } from '../src/core/domain/posReturn'
import { usePosReturnStore } from '../src/core/stores/posReturn'
import { usePosDocsStore } from '../src/core/stores/posDocs'
import { useSessionStore } from '../src/core/stores/session'
import type { ReturnableLine, ReturnableSale } from '../src/core/api/pos'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)
const shift = { id: 'sh1', cashier_id: 'u1', status: 'open', opened_at: '2026-12-05T04:00:00Z', opening_cash: 50000, closed_at: null, closed_by: null, closing_cash: null, expected_cash: null, difference: null, note: null }
const breadLine: ReturnableLine = { id: 'l1', product_id: 'p1', name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece', qty: '3.000', returned_qty: '1.000', unit_price: 4000, line_total: 12000 }
const cheeseLine: ReturnableLine = { id: 'l2', product_id: 'p2', name_uz: 'Pishloq', name_ru: 'Сыр', unit: 'kg', qty: '0.333', returned_qty: '0.000', unit_price: 1000, line_total: 333 }
const sale: ReturnableSale = { id: 's9', number: 42, status: 'completed', total: 12333, completed_at: '2026-12-05T08:00:00Z', cashier: { id: 'u1', username: 'ali' }, payment_method: 'cash', payments: [{ method: 'cash', amount: 12333 }], lines: [breadLine, cheeseLine] }
const report = {
  shift: { ...shift, status: 'closed', closed_at: '2026-12-05T12:00:00Z', closing_cash: 60000, expected_cash: 61000, difference: -1000 },
  cashier_username: 'ali', opening_cash: 50000, cash_sales: 15000, card_sales: 7000, cash_refunds: 4000, card_refunds: 0,
  expected_cash: 61000, closing_cash: 60000, difference: -1000, sales_count: 5, returns_count: 1, voided_count: 1
}

function stubApi(handler: (url: string, init?: RequestInit) => Response | undefined) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => handler(url, init) ?? fail('internal', 500))
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}
const returnBodies = (fetchFn: ReturnType<typeof stubApi>) =>
  fetchFn.mock.calls.filter(([url]) => url === '/api/staff/pos/returns').map(([, init]) => JSON.parse(String(init?.body)) as Record<string, unknown>)

async function mountPage(component: unknown, path: string, roles: string[] = ['cashier']) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/staff/pos', name: 'staff-pos', component: empty },
      { path: '/staff/pos/return', name: 'staff-pos-return', component: empty },
      { path: '/staff/pos/shifts', name: 'staff-pos-shifts', component: empty },
      { path: '/staff/pos/shifts/:id', name: 'staff-pos-shift-report', component: empty },
      { path: '/staff/pos/receipt/:kind/:id', name: 'staff-pos-receipt', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof PosReturnPage, {
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('return domain', () => {
  it('caps qty at sold minus returned, piece lines whole, weighed lines decimal', () => {
    expect(returnableMilli(breadLine)).toBe(2000)
    expect(parseReturnQty('2', breadLine)).toBe(2000)
    expect(parseReturnQty('3', breadLine)).toBeNull()
    expect(parseReturnQty('1.5', breadLine)).toBeNull()
    expect(parseReturnQty('0,2', cheeseLine)).toBe(200)
    expect(parseReturnQty('0.334', cheeseLine)).toBeNull()
    expect(parseReturnQty('', cheeseLine)).toBe(0)
  })

  it('previews refund with cumulative half-up so partial returns add up to the line total', () => {
    expect(refundPreview([cheeseLine], { l2: 333 })).toBe(333)
    const first = refundPreview([cheeseLine], { l2: 111 })
    const second = refundPreview([{ ...cheeseLine, returned_qty: '0.111' }], { l2: 222 })
    expect(first + second).toBe(333)
  })

  it('builds the payload only with picked lines and a 3..500 reason', () => {
    expect(buildReturnPayload('c1', 's9', [breadLine, cheeseLine], { l1: 1000 }, 'card', '  ok ')).toBeNull()
    expect(buildReturnPayload('c1', 's9', [breadLine, cheeseLine], {}, 'card', 'broken')).toBeNull()
    expect(buildReturnPayload('c1', 's9', [breadLine, cheeseLine], { l1: 1000, l2: 0 }, 'card', ' stale   bread ')).toEqual({
      client_id: 'c1', sale_id: 's9', refund_method: 'card', reason: 'stale bread', lines: [{ sale_line_id: 'l1', qty: '1' }]
    })
  })
})

describe('returns page', () => {
  function returnApi(returnResponses: Response[]) {
    return stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift })
      if (url === '/api/staff/pos/sales/by-number/42') return json(sale)
      if (url === '/api/staff/pos/sales/by-number/7') return fail('sale.not_found', 404)
      if (url === '/api/staff/pos/returns') return returnResponses.shift()
      return undefined
    })
  }

  it('asks for an open shift first', async () => {
    stubApi((url) => (url === '/api/staff/pos/shifts/current' ? json({ shift: null }) : undefined))
    const wrapper = await mountPage(PosReturnPage, '/staff/pos/return')
    expect(wrapper.find('[data-test="return-needs-shift"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="return-number"]').exists()).toBe(false)
  })

  it('shows a lookup error for an unknown number', async () => {
    returnApi([])
    const wrapper = await mountPage(PosReturnPage, '/staff/pos/return')
    await wrapper.find('[data-test="return-number"]').setValue('7')
    await wrapper.find('[data-test="return-find"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="return-lookup-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="return-line"]').exists()).toBe(false)
  })

  it('picks lines within the limit, keeps client_id on failure and shows the refund and receipt link on success', async () => {
    const created = { id: 'r1', number: 3, sale_id: 's9', sale_number: 42, shift_id: 'sh1', cashier: { id: 'u1', username: 'ali' }, refund_method: 'card', total: 8000, reason: 'stale', created_at: '2026-12-05T09:00:00Z', lines: [] }
    const fetchFn = returnApi([fail('internal', 500), json(created, 201)])
    const wrapper = await mountPage(PosReturnPage, '/staff/pos/return')
    await wrapper.find('[data-test="return-number"]').setValue('42')
    await wrapper.find('[data-test="return-find"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="return-line"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="return-line-available"]').text()).toContain('2 pcs')

    await wrapper.find('[data-test="return-more"]').trigger('click')
    await wrapper.find('[data-test="return-more"]').trigger('click')
    await wrapper.find('[data-test="return-more"]').trigger('click')
    expect((wrapper.find('[data-test="return-qty"]').element as HTMLInputElement).value).toBe('2')
    await wrapper.find('[data-test="refund-card"]').setValue(true)
    await wrapper.find('[data-test="return-reason"]').setValue('stale')
    expect(wrapper.find('[data-test="return-preview"]').text()).toContain('8 000')

    await wrapper.find('[data-test="return-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="return-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="return-retry-hint"]').exists()).toBe(true)

    await wrapper.find('[data-test="return-submit"]').trigger('click')
    await flushPromises()
    const bodies = returnBodies(fetchFn)
    expect(bodies).toHaveLength(2)
    expect(bodies[1]?.client_id).toBe(bodies[0]?.client_id)
    expect(bodies[0]).toMatchObject({ sale_id: 's9', refund_method: 'card', reason: 'stale', lines: [{ sale_line_id: 'l1', qty: '2' }] })
    expect(wrapper.find('[data-test="return-done-total"]').text()).toContain('8 000')
    expect(wrapper.find('[data-test="return-receipt-link"]').attributes('href')).toBe('/staff/pos/receipt/return/r1')
  })

  it('cannot submit a return against a voided sale', () => {
    setActivePinia(createPinia())
    const store = usePosReturnStore()
    store.sale = { ...sale, status: 'voided' }
    store.step('l1', 1)
    store.reason = 'stale'
    expect(store.canSubmit).toBe(false)
    store.sale = { ...sale }
    expect(store.canSubmit).toBe(true)
  })

  async function pickAndSubmit(wrapper: Awaited<ReturnType<typeof mountPage>>) {
    await wrapper.find('[data-test="return-number"]').setValue('42')
    await wrapper.find('[data-test="return-find"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="return-more"]').trigger('click')
    await wrapper.find('[data-test="return-reason"]').setValue('stale')
    await wrapper.find('[data-test="return-submit"]').trigger('click')
    await flushPromises()
  }

  it('reloads the sale after return_exceeds and keeps the error visible', async () => {
    const fetchFn = returnApi([fail('sale.return_exceeds', 409)])
    const wrapper = await mountPage(PosReturnPage, '/staff/pos/return')
    await pickAndSubmit(wrapper)
    expect(fetchFn.mock.calls.filter(([url]) => url === '/api/staff/pos/sales/by-number/42')).toHaveLength(2)
    expect(wrapper.find('[data-test="return-error"]').text()).toBe(messages.en.errors.sale.return_exceeds)
    expect(wrapper.findAll('[data-test="return-line"]')).toHaveLength(2)
  })

  it('reloads the shift after shift_required so the open-shift prompt shows', async () => {
    let shiftCalls = 0
    stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift: shiftCalls++ === 0 ? shift : null })
      if (url === '/api/staff/pos/sales/by-number/42') return json(sale)
      if (url === '/api/staff/pos/returns') return fail('pos.shift_required', 409)
      return undefined
    })
    const wrapper = await mountPage(PosReturnPage, '/staff/pos/return')
    await pickAndSubmit(wrapper)
    expect(shiftCalls).toBe(2)
    expect(wrapper.find('[data-test="return-needs-shift"]').exists()).toBe(true)
  })

  it('flags a typed qty over the limit and disables submit', async () => {
    returnApi([])
    const wrapper = await mountPage(PosReturnPage, '/staff/pos/return')
    await wrapper.find('[data-test="return-number"]').setValue('42')
    await wrapper.find('[data-test="return-find"]').trigger('click')
    await flushPromises()
    const inputs = wrapper.findAll('[data-test="return-qty"]')
    await inputs[1]?.setValue('0.5')
    await wrapper.find('[data-test="return-reason"]').setValue('wrong item')
    expect(wrapper.find('[data-test="return-qty-invalid"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="return-submit"]').attributes('disabled')).toBeDefined()
  })
})

describe('receipt page', () => {
  it('renders the sale receipt and prints', async () => {
    const receipt = {
      kind: 'sale', id: 's9', number: 42, sale_number: null, status: 'completed', at: '2026-12-05T08:00:00Z', cashier: 'ali', store_name: 'Shop', header: 'Welcome', footer: 'Thanks',
      lines: [{ name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece', qty: '2.000', unit_price: 4000, line_total: 8000 }],
      total: 8000, payments: [{ method: 'cash', amount: 3000 }, { method: 'card', amount: 5000 }], cash_tendered: 5000, change: 2000
    }
    stubApi((url) => (url === '/api/staff/pos/receipts/sale/s9' ? json(receipt) : undefined))
    const print = vi.fn()
    vi.stubGlobal('print', print)
    const wrapper = await mountPage(PosReceiptPage, '/staff/pos/receipt/sale/s9')
    expect(wrapper.find('[data-test="receipt-store"]').text()).toBe('Shop')
    expect(wrapper.find('[data-test="receipt-header"]').text()).toBe('Welcome')
    expect(wrapper.find('[data-test="receipt-number"]').text()).toBe('Sale No. 42')
    expect(wrapper.find('[data-test="receipt-time"]').text()).toContain('13:00')
    expect(wrapper.find('[data-test="receipt-cashier"]').text()).toContain('ali')
    const line = wrapper.find('[data-test="receipt-line"]').text()
    expect(line).toContain('Non')
    expect(line).toContain('2 pcs')
    expect(line).toContain('8 000')
    expect(wrapper.findAll('[data-test="receipt-payment"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="receipt-tendered"]').text()).toContain('5 000')
    expect(wrapper.find('[data-test="receipt-change"]').text()).toContain('2 000')
    expect(wrapper.find('[data-test="receipt-footer"]').text()).toBe('Thanks')
    await wrapper.find('[data-test="receipt-print"]').trigger('click')
    expect(print).toHaveBeenCalledOnce()
  })

  it('shows an error with retry when the receipt fails to load', async () => {
    stubApi(() => undefined)
    const wrapper = await mountPage(PosReceiptPage, '/staff/pos/receipt/return/r1')
    expect(wrapper.find('[data-test="receipt-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="receipt"]').exists()).toBe(false)
  })
})

describe('shift report and list', () => {
  it('shows every report number', async () => {
    stubApi((url) => (url === '/api/staff/pos/shifts/sh1/report' ? json(report) : undefined))
    const wrapper = await mountPage(PosShiftReportPage, '/staff/pos/shifts/sh1')
    expect(wrapper.find('[data-test="report-cashier"]').text()).toContain('ali')
    expect(wrapper.find('[data-test="report-openingCash"]').text()).toContain('50 000')
    expect(wrapper.find('[data-test="report-cashSales"]').text()).toContain('15 000')
    expect(wrapper.find('[data-test="report-cardSales"]').text()).toContain('7 000')
    expect(wrapper.find('[data-test="report-cashRefunds"]').text()).toContain('4 000')
    expect(wrapper.find('[data-test="report-expected"]').text()).toContain('61 000')
    expect(wrapper.find('[data-test="report-counted"]').text()).toContain('60 000')
    expect(wrapper.find('[data-test="report-difference"]').text()).toContain('1 000')
    expect(wrapper.find('[data-test="report-sales-count"]').text()).toBe('5')
    expect(wrapper.find('[data-test="report-returns-count"]').text()).toBe('1')
    expect(wrapper.find('[data-test="report-status-closed"]').exists()).toBe(true)
  })

  it('lists shifts; only admin sees the cashier filter which sends cashier_id', async () => {
    const fetchFn = stubApi((url) => (url.startsWith('/api/staff/pos/shifts') ? json({ items: [report] }) : undefined))
    const cashier = await mountPage(PosShiftsPage, '/staff/pos/shifts')
    expect(cashier.findAll('[data-test="shift-row"]')).toHaveLength(1)
    expect(cashier.find('[data-test="shifts-cashier"]').exists()).toBe(false)
    const admin = await mountPage(PosShiftsPage, '/staff/pos/shifts', ['admin'])
    await admin.find('[data-test="shifts-cashier"]').setValue('u1')
    await flushPromises()
    expect(fetchFn.mock.calls.map(([url]) => url)).toContain('/api/staff/pos/shifts?cashier_id=u1')
  })

  it('clears shifts on a failed load and keeps the cashier filter from the last good load', async () => {
    let failNext = false
    stubApi((url) => {
      if (!url.startsWith('/api/staff/pos/shifts')) return undefined
      return failNext ? fail('internal', 500) : json({ items: [report] })
    })
    const admin = await mountPage(PosShiftsPage, '/staff/pos/shifts', ['admin'])
    expect(admin.findAll('[data-test="shifts-cashier"] option')).toHaveLength(2)
    failNext = true
    await admin.find('[data-test="shifts-cashier"]').setValue('u1')
    await flushPromises()
    expect(usePosDocsStore().shifts).toEqual([])
    expect(admin.find('[data-test="shifts-error"]').exists()).toBe(true)
    expect(admin.find('[data-test="shift-row"]').exists()).toBe(false)
    expect(admin.findAll('[data-test="shifts-cashier"] option')).toHaveLength(2)
  })

  it('shows empty and error states', async () => {
    stubApi((url) => (url === '/api/staff/pos/shifts' ? json({ items: [] }) : undefined))
    const empty = await mountPage(PosShiftsPage, '/staff/pos/shifts')
    expect(empty.find('[data-test="shifts-empty"]').exists()).toBe(true)
    stubApi(() => undefined)
    const failed = await mountPage(PosShiftsPage, '/staff/pos/shifts')
    expect(failed.find('[data-test="shifts-error"]').exists()).toBe(true)
  })
})

describe('session scope', () => {
  it('logout clears return and report state', async () => {
    stubApi((url) => (url === '/api/auth/logout' ? json({}) : undefined))
    setActivePinia(createPinia())
    const ret = usePosReturnStore()
    const docs = usePosDocsStore()
    ret.sale = sale as never
    ret.reason = 'stale'
    docs.report = report as never
    const session = useSessionStore()
    session.status = 'signed_in'
    await session.logout()
    expect(ret.sale).toBeNull()
    expect(ret.reason).toBe('')
    expect(docs.report).toBeNull()
  })
})
