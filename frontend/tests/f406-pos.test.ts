// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import PosPage from '../src/ui/staff/pos/PosPage.vue'
import PosShiftPage from '../src/ui/staff/pos/PosShiftPage.vue'
import SalesPage from '../src/ui/staff/sales/SalesPage.vue'
import { messages } from '../src/core/i18n'
import { routes } from '../src/router/routes'
import { buildPayments, changeFor, splitParts } from '../src/core/domain/pos'
import { usePosStore } from '../src/core/stores/pos'
import { usePosCartStore, useQuickSellStore } from '../src/core/stores/quickSell'
import { useSessionStore } from '../src/core/stores/session'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)
const bread = { id: 'p1', name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece', step: '1.000', is_weighed: false, price: 4000, active: true, barcodes: ['1111'] }
const shift = { id: 'sh1', cashier_id: 'u1', status: 'open', opened_at: '2026-12-05T04:00:00Z', opening_cash: 50000, closed_at: null, closed_by: null, closing_cash: null, expected_cash: null, difference: null, note: null }

function posSale(overrides: Record<string, unknown> = {}) {
  return {
    id: 's9', number: 42, status: 'completed', payment_method: 'split', total: 8000, completed_at: '2026-12-05T08:00:00Z',
    cashier: { id: 'u1', username: 'ali' }, void_reason: null, voided_at: null,
    lines: [{ product_id: 'p1', name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece', qty: '2.000', unit_price: 4000, line_total: 8000 }],
    payments: [{ method: 'cash', amount: 3000 }, { method: 'card', amount: 5000 }], cash_tendered: 5000, change: 2000, shift_id: 'sh1',
    ...overrides
  }
}

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response> | undefined

function stubApi(handler: Handler) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = await handler(url, init)
    if (handled) return handled
    if (url.startsWith('/api/staff/barcodes/1111')) return json({ product: bread })
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const bodyOf = (fetchFn: ReturnType<typeof stubApi>, path: string) =>
  fetchFn.mock.calls.filter(([url]) => url === path).map(([, init]) => JSON.parse(String(init?.body)) as Record<string, unknown>)

async function mountPage(component: unknown) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles: ['cashier'], locale: 'uz', impersonator: null } as unknown as Me
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/staff/pos', name: 'staff-pos', component: empty },
      { path: '/staff/pos/shift', name: 'staff-pos-shift', component: empty },
      { path: '/staff/pos/receipt/:kind/:id', name: 'staff-pos-receipt', component: empty },
      { path: '/staff/pos/return', name: 'staff-pos-return', component: empty },
      { path: '/staff/pos/shifts', name: 'staff-pos-shifts', component: empty },
      { path: '/staff/pos/shifts/:id', name: 'staff-pos-shift-report', component: empty }
    ]
  })
  await router.push('/staff/pos')
  const wrapper = mount(component as typeof PosPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

function wedge(code: string) {
  for (const key of [...code, 'Enter']) window.dispatchEvent(new KeyboardEvent('keydown', { key }))
}

async function addBreadTwice() {
  wedge('1111')
  await flushPromises()
  wedge('1111')
  await flushPromises()
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('pos payment maths', () => {
  it.each([
    [8000, { side: 'cash', amount: 3000 }, { cash: 3000, card: 5000 }],
    [8000, { side: 'card', amount: 3000 }, { cash: 5000, card: 3000 }],
    [8000, { side: 'cash', amount: 9000 }, { cash: 9000, card: 0 }],
    [8000, { side: 'cash', amount: null }, { cash: null, card: null }]
  ] as const)('fills the other split part for %i %o', (total, entry, expected) => {
    expect(splitParts(total, entry)).toEqual(expected)
  })

  it('builds payments only when both split parts are positive and sum to the total', () => {
    expect(buildPayments('cash', 8000, { side: 'cash', amount: null })).toEqual([{ method: 'cash', amount: 8000 }])
    expect(buildPayments('card', 8000, { side: 'cash', amount: null })).toEqual([{ method: 'card', amount: 8000 }])
    expect(buildPayments('split', 8000, { side: 'cash', amount: 3000 })).toEqual([{ method: 'cash', amount: 3000 }, { method: 'card', amount: 5000 }])
    expect(buildPayments('split', 8000, { side: 'cash', amount: 8000 })).toBeNull()
    expect(buildPayments('split', 8000, { side: 'card', amount: 9000 })).toBeNull()
    expect(buildPayments('cash', 0, { side: 'cash', amount: null })).toBeNull()
  })

  it('computes change against the cash part only', () => {
    expect(changeFor(5000, 3000)).toBe(2000)
    expect(changeFor(2000, 3000)).toBe(-1000)
    expect(changeFor(null, 3000)).toBeNull()
    expect(changeFor(5000, 0)).toBeNull()
  })
})

describe('pos page', () => {
  it('shows the open-shift form without a shift and opens one with an integer amount', async () => {
    let current: typeof shift | null = null
    const fetchFn = stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift: current })
      if (url === '/api/staff/pos/shifts/open') {
        current = shift
        return json(shift, 201)
      }
      return undefined
    })
    const wrapper = await mountPage(PosPage)
    expect(wrapper.find('[data-test="open-shift"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="sale-search"]').exists()).toBe(false)
    await wrapper.find('[data-test="opening-cash"]').setValue('50 000abc')
    expect((wrapper.find('[data-test="opening-cash"]').element as HTMLInputElement).value).toBe('50000')
    await wrapper.find('[data-test="open-shift"]').trigger('submit')
    await flushPromises()
    expect(bodyOf(fetchFn, '/api/staff/pos/shifts/open')).toEqual([{ opening_cash: 50000 }])
    expect(wrapper.find('[data-test="open-shift"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="sale-search"]').exists()).toBe(true)
  })

  it('keeps the form and shows the error when opening fails', async () => {
    stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift: null })
      if (url === '/api/staff/pos/shifts/open') return fail('pos.cash_invalid', 422)
      return undefined
    })
    const wrapper = await mountPage(PosPage)
    await wrapper.find('[data-test="opening-cash"]').setValue('100')
    await wrapper.find('[data-test="open-shift"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="open-shift"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="pos-error"]').text()).toBe(messages.en.errors.pos.cash_invalid)
  })

  it('sells with a split payment, fills the other part, shows change and links the receipt', async () => {
    const fetchFn = stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift })
      if (url === '/api/staff/pos/sales') return json(posSale(), 201)
      return undefined
    })
    const wrapper = await mountPage(PosPage)
    await addBreadTwice()
    expect(wrapper.find('[data-test="pos-total"]').text()).toContain('8 000')
    expect(wrapper.find('[data-test="return-link"]').attributes('href')).toBe('/staff/pos/return')
    expect(wrapper.find('[data-test="shifts-link"]').attributes('href')).toBe('/staff/pos/shifts')
    await wrapper.find('[data-test="pos-pay-split"]').trigger('change')
    await wrapper.find('[data-test="split-cash"]').setValue('3000')
    expect((wrapper.find('[data-test="split-card"]').element as HTMLInputElement).value).toBe('5000')
    await wrapper.find('[data-test="tendered"]').setValue('5000')
    expect(wrapper.find('[data-test="pos-change"]').text()).toContain('2 000')
    await wrapper.find('[data-test="pos-complete"]').trigger('click')
    await flushPromises()
    const [body] = bodyOf(fetchFn, '/api/staff/pos/sales')
    expect(body).toMatchObject({ lines: [{ product_id: 'p1', qty: '2' }], payments: [{ method: 'cash', amount: 3000 }, { method: 'card', amount: 5000 }], cash_tendered: 5000 })
    expect(wrapper.find('[data-test="pos-done-number"]').text()).toContain('42')
    expect(wrapper.find('[data-test="pos-done-change"]').text()).toContain('2 000')
    expect(wrapper.find('[data-test="print-receipt"]').attributes('href')).toBe('/staff/pos/receipt/sale/s9')
  })

  it('disables completing while split parts do not add up', async () => {
    stubApi((url) => (url === '/api/staff/pos/shifts/current' ? json({ shift }) : undefined))
    const wrapper = await mountPage(PosPage)
    await addBreadTwice()
    await wrapper.find('[data-test="pos-pay-split"]').trigger('change')
    await wrapper.find('[data-test="split-card"]').setValue('8000')
    expect(wrapper.find('[data-test="split-mismatch"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="pos-complete"]').attributes('disabled')).toBeDefined()
  })

  it('keeps the client id after a failed sale and reuses it on retry', async () => {
    let attempt = 0
    const fetchFn = stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift })
      if (url === '/api/staff/pos/sales') return ++attempt === 1 ? fail('internal', 500) : json(posSale({ payment_method: 'cash', payments: [{ method: 'cash', amount: 8000 }], cash_tendered: null, change: null }), 200)
      return undefined
    })
    const wrapper = await mountPage(PosPage)
    await addBreadTwice()
    await wrapper.find('[data-test="pos-complete"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="pos-retry-hint"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-test="cart-line"]')).toHaveLength(1)
    await wrapper.find('[data-test="pos-complete"]').trigger('click')
    await flushPromises()
    const ids = bodyOf(fetchFn, '/api/staff/pos/sales').map((b) => b.client_id)
    expect(ids).toHaveLength(2)
    expect(ids[0]).toBe(ids[1])
    expect(wrapper.find('[data-test="pos-replay"]').exists()).toBe(true)
  })

  it('returns to the open-shift form when the server says the shift is gone', async () => {
    stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift })
      if (url === '/api/staff/pos/sales') return fail('pos.shift_required', 409)
      return undefined
    })
    const wrapper = await mountPage(PosPage)
    await addBreadTwice()
    await wrapper.find('[data-test="pos-complete"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="open-shift"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="pos-error"]').text()).toBe(messages.en.errors.pos.shift_required)
  })

  it('ignores an out-of-order shift response', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const resolvers: ((value: typeof shift | null) => void)[] = []
    const client = { currentShift: () => new Promise<typeof shift | null>((resolve) => resolvers.push(resolve)) } as never
    const pos = usePosStore()
    const first = pos.loadShift(client)
    const second = pos.loadShift(client)
    resolvers[1]?.(shift)
    await second
    resolvers[0]?.(null)
    await first
    expect(pos.shift?.id).toBe('sh1')
  })
})

describe('pos shift close', () => {
  it('closes the shift and shows expected, counted and difference', async () => {
    const fetchFn = stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift })
      if (url === '/api/staff/pos/shifts/sh1/close') return json({ ...shift, status: 'closed', closing_cash: 57000, expected_cash: 58000, difference: -1000, note: 'short' })
      return undefined
    })
    const wrapper = await mountPage(PosShiftPage)
    await wrapper.find('[data-test="closing-cash"]').setValue('57000')
    await wrapper.find('[data-test="closing-note"]').setValue('  short ')
    await wrapper.find('[data-test="close-shift"]').trigger('submit')
    await wrapper.find('[data-test="close-shift-confirm"]').trigger('click')
    await flushPromises()
    expect(bodyOf(fetchFn, '/api/staff/pos/shifts/sh1/close')).toEqual([{ closing_cash: 57000, note: 'short' }])
    expect(wrapper.find('[data-test="shift-expected"]').text()).toContain('58 000')
    expect(wrapper.find('[data-test="shift-counted"]').text()).toContain('57 000')
    expect(wrapper.find('[data-test="shift-difference"]').text()).toContain('1 000')
    expect(wrapper.find('[data-test="shift-report-link"]').attributes('href')).toBe('/staff/pos/shifts/sh1')
  })

  it('keeps the form with the error when closing fails', async () => {
    stubApi((url) => {
      if (url === '/api/staff/pos/shifts/current') return json({ shift })
      if (url === '/api/staff/pos/shifts/sh1/close') return fail('internal', 500)
      return undefined
    })
    const wrapper = await mountPage(PosShiftPage)
    await wrapper.find('[data-test="closing-cash"]').setValue('57000')
    await wrapper.find('[data-test="close-shift"]').trigger('submit')
    await wrapper.find('[data-test="close-shift-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="close-shift"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="shift-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="shift-result"]').exists()).toBe(false)
  })
})

describe('pos review fixes', () => {
  it('asks to confirm before closing the shift and sends nothing on cancel', async () => {
    const fetchFn = stubApi((url) => (url === '/api/staff/pos/shifts/current' ? json({ shift }) : undefined))
    const wrapper = await mountPage(PosShiftPage)
    await wrapper.find('[data-test="closing-cash"]').setValue('57000')
    await wrapper.find('[data-test="close-shift"]').trigger('submit')
    expect(wrapper.find('[data-test="close-confirm-text"]').text()).toBe(messages.en.pos.closeConfirm)
    expect(wrapper.find('[data-test="close-shift-submit"]').exists()).toBe(false)
    await wrapper.find('[data-test="close-shift-cancel"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="close-confirm-text"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="close-shift-submit"]').exists()).toBe(true)
    expect(bodyOf(fetchFn, '/api/staff/pos/shifts/sh1/close')).toEqual([])
  })

  it('drops stray non-digits from the split inputs', async () => {
    stubApi((url) => (url === '/api/staff/pos/shifts/current' ? json({ shift }) : undefined))
    const wrapper = await mountPage(PosPage)
    await addBreadTwice()
    await wrapper.find('[data-test="pos-pay-split"]').trigger('change')
    await wrapper.find('[data-test="split-cash"]').setValue('3a0x00')
    expect((wrapper.find('[data-test="split-cash"]').element as HTMLInputElement).value).toBe('3000')
    expect((wrapper.find('[data-test="split-card"]').element as HTMLInputElement).value).toBe('5000')
    await wrapper.find('[data-test="split-card"]').setValue('5,000 ')
    expect((wrapper.find('[data-test="split-card"]').element as HTMLInputElement).value).toBe('5000')
  })

  it('shows a split POS sale on the Sales page with its cash and card parts', async () => {
    stubApi((url) => (url === '/api/staff/sales' ? json({ items: [posSale()], totals: { cash: 3000, card: 5000, count: 1 } }) : undefined))
    const wrapper = await mountPage(SalesPage)
    await wrapper.find('[data-test="sale-row"]').trigger('click')
    expect(wrapper.find('[data-test="sale-payment"]').text()).toContain(messages.en.salesDay.split)
    expect(wrapper.find('[data-test="sale-part-cash"]').text()).toContain(messages.en.salesDay.cash)
    expect(wrapper.find('[data-test="sale-part-cash"]').text()).toContain('3 000')
    expect(wrapper.find('[data-test="sale-part-card"]').text()).toContain(messages.en.salesDay.card)
    expect(wrapper.find('[data-test="sale-part-card"]').text()).toContain('5 000')
  })

  it('has the split label in every locale with the Uzbek okina', () => {
    expect(messages.uz.salesDay.split).toContain('ʻ')
    expect(messages.ru.salesDay.split).toBeTruthy()
    expect(messages.en.salesDay.split).toBeTruthy()
  })
})

describe('pos access and session', () => {
  it('registers the POS routes for seller roles only', () => {
    const staff = routes.find((route) => route.path === '/staff')
    const names = ['staff-pos', 'staff-pos-shift', 'staff-pos-receipt']
    for (const name of names) expect(staff?.children?.find((child) => child.name === name)?.meta?.roles).toEqual(['cashier', 'admin', 'owner'])
  })

  it('clears the POS state when the user signs out', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    vi.stubGlobal('fetch', vi.fn(async () => json({}, 200)))
    const pos = usePosStore()
    const cart = usePosCartStore()
    pos.shift = shift as never
    pos.clientId = 'c1'
    cart.addProduct(bread as never)
    useQuickSellStore().addProduct(bread as never)
    await useSessionStore().logout()
    expect(pos.shift).toBeNull()
    expect(pos.clientId).toBeNull()
    expect(cart.lines).toHaveLength(0)
    expect(useQuickSellStore().lines).toHaveLength(0)
  })
})
