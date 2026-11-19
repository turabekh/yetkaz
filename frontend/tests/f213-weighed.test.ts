// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import PickListPage from '../src/ui/staff/picking/PickListPage.vue'
import CustomerOrderPage from '../src/ui/customer/orders/OrderPage.vue'
import AdminOrderPage from '../src/ui/admin/orders/OrderPage.vue'
import PickQueuePage from '../src/ui/staff/picking/PickQueuePage.vue'
import { translateErrorCode } from '../src/core/i18n/errors'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { queueKey, usePickListStore } from '../src/core/stores/picking'
import { entryToQty, pressPad, weighedLineTotal, type PadKey } from '../src/core/domain/weighing'
import type { Me } from '../src/core/api/types'
import type { PickLine } from '../src/core/api/picking'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

function weighed(overrides: Partial<PickLine> = {}): PickLine {
  return {
    id: 'w', product_id: 'p-w', name_uz: 'Olma', name_ru: 'Яблоки', unit: 'kg', step: '0.100', is_weighed: true, requested_qty: '2.000', picked_qty: null,
    status: 'pending', shelf_location: 'A-1', zone: 'A', barcodes: [], unit_price: 12000, line_total: 24000, weight_approval: null, request: null, ...overrides
  }
}
function list(line: PickLine = weighed()) {
  return { id: 'o1', number: 7, status: 'picking', customer_first_name: 'Zara', placed_at: '2026-11-19T09:30:00Z', substitution_policy: null, note: null, picker: { id: 'u1', name: 'ali' }, progress: { done: 0, total: 1 }, lines: [line] }
}

const bodies: unknown[] = []
const mounted: { unmount: () => void }[] = []
function stub(handler: (url: string, init?: RequestInit) => Response | undefined) {
  bodies.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') bodies.push({ url, body: JSON.parse(String(init.body ?? '{}')) })
    return handler(url, init) ?? fail('internal', 500)
  }))
}
function setOnline(value: boolean) {
  Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => value })
}
const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }

async function mountAt(component: unknown, path: string, pattern: string, roles: string[]) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: pattern, component: { template: '<div />' } }, { path: '/admin/orders', name: 'admin-orders', component: { template: '<div />' } }, { path: '/:rest(.*)*', component: { template: '<div />' } }] })
  await router.push(path)
  const wrapper = mount(component as typeof PickListPage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  localStorage.clear()
  setOnline(true)
})
afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('number pad rules', () => {
  const cases: [PadKey[], string, string | null][] = [
    [['2', ',', '1', '5'], '2,15', '2.150'],
    [[','], '0,', null],
    [['0', '0', '5'], '5', '5.000'],
    [['1', ',', ',', '2'], '1,2', '1.200'],
    [['1', ',', '2', '3', '4', '5'], '1,234', '1.234'],
    [['9', '9', '9', '9', '9', '9'], '99999', '99999.000'],
    [['2', ',', '5', 'back', 'back'], '2', '2.000'],
    [['0'], '0', null]
  ]
  it.each(cases)('keys %j give %s', (keys, entry, qty) => {
    const text = keys.reduce((acc, key) => pressPad(acc, key), '')
    expect(text).toBe(entry)
    expect(entryToQty(text)).toBe(qty)
  })
  it('rounds the live line total half up', () => {
    expect(weighedLineTotal('2.150', 12000)).toBe(25800)
    expect(weighedLineTotal('0.333', 1500)).toBe(500)
    expect(weighedLineTotal(null, 1000)).toBeNull()
  })
})

async function weighOnPage(keys: string[]) {
  const wrapper = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id', ['picker'])
  await wrapper.get('[data-test="pick-check"]').trigger('click')
  expect(wrapper.get('[data-test="weigh-requested"]').text()).toBe('Soʻralgan 2 kg')
  expect(wrapper.get('[data-test="weigh-unit"]').text()).toBe('kg')
  for (const key of keys) await wrapper.get(`[data-test="weigh-key-${key}"]`).trigger('click')
  return wrapper
}

describe('picker weighs a line', () => {
  it('within the limit the line shows requested and weighed', async () => {
    stub((url) => {
      if (url === '/api/staff/picking/orders/o1') return json(list())
      if (url.endsWith('/items/w/pick')) return json(weighed({ status: 'picked', picked_qty: '2.150', line_total: 25800 }))
      return undefined
    })
    const wrapper = await weighOnPage(['2', ',', '1', '5'])
    expect(wrapper.get('[data-test="weigh-entry"]').text()).toBe('2,15')
    expect(wrapper.get('[data-test="weigh-total"]').text()).toContain('25 800')
    await wrapper.get('[data-test="weigh-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="weigh-pad"]').exists()).toBe(false)
    expect(bodies).toEqual([{ url: '/api/staff/picking/orders/o1/items/w/pick', body: { client_action_id: expect.any(String), qty: '2.150' } }])
    expect(wrapper.get('[data-test="pick-qty"]').text()).toBe('Soʻralgan 2 kg · tortildi 2,15 kg')
  })

  it('over the limit the line waits for the customer and cannot be tapped', async () => {
    stub((url) => {
      if (url === '/api/staff/picking/orders/o1') return json(list())
      if (url.endsWith('/items/w/pick')) return json(weighed({ weight_approval: 'pending', request: { id: 'r1', proposed_qty: '2.500', proposed_line_total: 30000 } }))
      return undefined
    })
    const wrapper = await weighOnPage(['2', ',', '5'])
    await wrapper.get('[data-test="weigh-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="pick-awaiting"]').text()).toBe('Mijoz javobini kutmoqda')
    expect(wrapper.get('[data-test="pick-check"]').attributes('disabled')).toBeDefined()
  })

  it('submit stays disabled for an empty entry', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json(list()) : undefined))
    const wrapper = await weighOnPage(['0'])
    expect(wrapper.get('[data-test="weigh-submit"]').attributes('disabled')).toBeDefined()
  })

  it('offline weighing keeps qty in the queue and replays it', async () => {
    stub((url) => {
      if (url === '/api/staff/picking/orders/o1') return json(list())
      if (url.endsWith('/items/w/pick')) return json(weighed({ status: 'picked', picked_qty: '1.800' }))
      return undefined
    })
    const wrapper = await weighOnPage([])
    setOnline(false)
    for (const key of ['1', ',', '8']) await wrapper.get(`[data-test="weigh-key-${key}"]`).trigger('click')
    await wrapper.get('[data-test="weigh-submit"]').trigger('click')
    await flushPromises()
    const stored = JSON.parse(localStorage.getItem(queueKey('u1', 'o1')) ?? '[]') as { qty: string; id: string }[]
    expect(stored).toEqual([expect.objectContaining({ kind: 'pick', itemId: 'w', qty: '1.800' })])
    expect(wrapper.get('[data-test="pick-qty"]').text()).toBe('Soʻralgan 2 kg · tortildi 1,8 kg')
    expect(bodies).toEqual([])
    setOnline(true)
    await usePickListStore().flush()
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/staff/picking/orders/o1/items/w/pick', body: { client_action_id: stored[0]?.id, qty: '1.800' } }])
  })
})

function customerOrder(answered = false) {
  const item = answered
    ? { id: 'i1', product_id: 'p1', name_uz: 'Olma', name_ru: 'Яблоки', unit: 'kg', requested_qty: '2.000', unit_price: 12000, line_total: 30000, status: 'picked', picked_qty: '2.500', weight_approval: 'approved', request: null }
    : { id: 'i1', product_id: 'p1', name_uz: 'Olma', name_ru: 'Яблоки', unit: 'kg', requested_qty: '2.000', unit_price: 12000, line_total: 24000, status: 'pending', picked_qty: null, weight_approval: 'pending', request: { id: 'r1', proposed_qty: '2.500', proposed_line_total: 30000 } }
  return {
    id: 'o1', number: 7, status: answered ? 'picking' : 'awaiting_customer', placed_at: '2026-11-19T09:30:00Z', version: '1', timeline: [], substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
    address: { lat: '0', lng: '0', landmark: 'Bozor', street: null, house: null, phone: '+998901234567', label: null }, delivery_zone_name: null,
    subtotal: answered ? 30000 : 24000, original_subtotal: 24000, delivery_fee: 5000, total: answered ? 35000 : 29000, note: null, items: [item]
  }
}

describe('customer answers an overweight request', () => {
  it('approving shows the new totals and removes the card', async () => {
    let release: (() => void) | null = null
    stub((url, init) => {
      if (url === '/api/orders/o1' && init?.method !== 'POST') return json(customerOrder())
      return undefined
    })
    const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === 'POST') {
        bodies.push({ url, body: JSON.parse(String(init.body)) })
        await new Promise<void>((resolve) => { release = resolve })
        return json(customerOrder(true))
      }
      if (url.startsWith('/api/orders/o1/status')) return json({ status: 'awaiting_customer', version: '1', changed: false })
      return json(customerOrder())
    })
    vi.stubGlobal('fetch', fetchFn)
    const wrapper = await mountAt(CustomerOrderPage, '/orders/o1', '/orders/:id', [])
    const card = wrapper.get('[data-test="order-approval"]')
    expect(card.get('[data-test="approval-requested"]').text()).toBe('Soʻralgan: 2 kg')
    expect(card.get('[data-test="approval-proposed"]').text()).toBe('Tortildi: 2,5 kg')
    expect(card.get('[data-test="approval-price"]').text()).toContain('30 000')
    await card.get('[data-test="approval-approve"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="approval-approve"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="approval-reject"]').attributes('disabled')).toBeDefined()
    expect(bodies).toEqual([{ url: '/api/orders/o1/approvals/r1', body: { decision: 'approve' } }])
    ;(release as unknown as () => void)()
    await flushPromises()
    expect(wrapper.find('[data-test="order-approval"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="order-total"]').text()).toContain('35 000')
    expect(wrapper.get('[data-test="order-original"]').text()).toContain('24 000')
  })

  it('a failed reject shows the error and keeps the card with enabled buttons', async () => {
    stub((url, init) => {
      if (init?.method === 'POST') return fail('approval.not_pending', 409)
      if (url.startsWith('/api/orders/o1/status')) return json({ status: 'awaiting_customer', version: '1', changed: false })
      return json(customerOrder())
    })
    const wrapper = await mountAt(CustomerOrderPage, '/orders/o1', '/orders/:id', [])
    await wrapper.get('[data-test="approval-reject"]').trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/orders/o1/approvals/r1', body: { decision: 'reject' } }])
    expect(wrapper.get('[data-test="approval-error"]').text()).toBe('Bu soʻrovga allaqachon javob berilgan.')
    expect(wrapper.find('[data-test="order-approval"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="approval-reject"]').attributes('disabled')).toBeUndefined()
  })
})

function adminOrder(answered = false) {
  const base = customerOrder(answered)
  return {
    ...base, source: 'catalog', customer: { id: 'c1', name: 'Zara', phone: '+998901234567' }, delivery_zone_id: null, events: [], allowed_events: [],
    address: { ...base.address }, items: base.items.map((item) => ({ ...item }))
  }
}

describe('admin answers on behalf of the customer', () => {
  it('sends the decision with the note and shows the updated order', async () => {
    stub((url, init) => {
      if (init?.method === 'POST') return json(adminOrder(true))
      if (url === '/api/admin/orders/o1') return json(adminOrder())
      return undefined
    })
    const wrapper = await mountAt(AdminOrderPage, '/admin/orders/o1', '/admin/orders/:id', ['operator'])
    expect(wrapper.get('[data-test="approval-line"]').text()).toContain('2,5')
    await wrapper.get('[data-test="approval-note"]').setValue('Telefonda rozi')
    await wrapper.get('[data-test="approval-approve"]').trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/admin/orders/o1/approvals/r1', body: { decision: 'approve', note: 'Telefonda rozi' } }])
    expect(wrapper.find('[data-test="order-approvals"]').exists()).toBe(false)
  })

  it('a failed answer keeps the request listed', async () => {
    stub((url, init) => {
      if (init?.method === 'POST') return fail('approval.not_pending', 409)
      if (url === '/api/admin/orders/o1') return json(adminOrder())
      return undefined
    })
    const wrapper = await mountAt(AdminOrderPage, '/admin/orders/o1', '/admin/orders/:id', ['operator'])
    await wrapper.get('[data-test="approval-reject"]').trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/admin/orders/o1/approvals/r1', body: { decision: 'reject' } }])
    expect(wrapper.find('[data-test="order-approval"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="approval-reject"]').attributes('disabled')).toBeUndefined()
  })
})

describe('review fixes', () => {
  it('a cancelled order with a stale pending request shows no approval card', async () => {
    const order = { ...customerOrder(), status: 'cancelled' }
    stub((url) => (url.startsWith('/api/orders/o1/status') ? json({ status: 'cancelled', version: '1', changed: false }) : json(order)))
    const wrapper = await mountAt(CustomerOrderPage, '/orders/o1', '/orders/:id', [])
    expect(wrapper.get('[data-test="order-number"]').text()).toBe('Buyurtma №7')
    expect(wrapper.find('[data-test="order-approval"]').exists()).toBe(false)
  })

  it('the customer item line shows the weighed quantity', async () => {
    stub((url) => (url.startsWith('/api/orders/o1/status') ? json({ status: 'picking', version: '1', changed: false }) : json(customerOrder(true))))
    const wrapper = await mountAt(CustomerOrderPage, '/orders/o1', '/orders/:id', [])
    expect(wrapper.get('[data-test="order-item"] .order__meta').text()).toMatch(/^2,5 kg × 12 000/)
  })

  it('an overweight entry asks for confirmation before sending', async () => {
    stub((url) => {
      if (url === '/api/staff/picking/orders/o1') return json({ ...list(), overweight_pct: 10 })
      if (url.endsWith('/items/w/pick')) return json(weighed({ weight_approval: 'pending', request: { id: 'r1', proposed_qty: '2.500', proposed_line_total: 30000 } }))
      return undefined
    })
    const wrapper = await weighOnPage(['2', ',', '5'])
    await wrapper.get('[data-test="weigh-submit"]').trigger('click')
    expect(wrapper.get('[data-test="weigh-confirm"]').text()).toBe('Bu soʻralgandan 25% koʻp. Mijozdan soʻraymizmi?')
    expect(bodies).toEqual([])
    await wrapper.get('[data-test="weigh-confirm-ask"]').trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/staff/picking/orders/o1/items/w/pick', body: { client_action_id: expect.any(String), qty: '2.500' } }])
    expect(wrapper.get('[data-test="pick-awaiting"]').text()).toBe('Mijoz javobini kutmoqda')
  })

  it('weighing again from the confirm sheet sends nothing', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json({ ...list(), overweight_pct: 10 }) : undefined))
    const wrapper = await weighOnPage(['2', ',', '5'])
    await wrapper.get('[data-test="weigh-submit"]').trigger('click')
    await wrapper.get('[data-test="weigh-confirm-back"]').trigger('click')
    expect(wrapper.find('[data-test="weigh-confirm"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="weigh-key-1"]').exists()).toBe(true)
    expect(bodies).toEqual([])
  })

  it('exactly at the limit is sent without asking', async () => {
    stub((url) => {
      if (url === '/api/staff/picking/orders/o1') return json({ ...list(), overweight_pct: 10 })
      if (url.endsWith('/items/w/pick')) return json(weighed({ status: 'picked', picked_qty: '2.200' }))
      return undefined
    })
    const wrapper = await weighOnPage(['2', ',', '2'])
    await wrapper.get('[data-test="weigh-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="weigh-confirm"]').exists()).toBe(false)
    expect(bodies).toHaveLength(1)
  })

  it('offline overweight marks the line awaiting, not picked', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json({ ...list(), overweight_pct: 10 }) : undefined))
    const wrapper = await weighOnPage(['2', ',', '5'])
    setOnline(false)
    await wrapper.get('[data-test="weigh-submit"]').trigger('click')
    await wrapper.get('[data-test="weigh-confirm-ask"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="pick-line"]').attributes('data-status')).toBe('pending')
    expect(wrapper.get('[data-test="pick-awaiting"]').text()).toBe('Mijoz javobini kutmoqda')
    expect(wrapper.get('[data-test="pick-progress"]').text()).toBe('0 / 1')
    expect(bodies).toEqual([])
  })

  it('scanning a weighed line opens the pad for it instead of sending', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json({ ...list(weighed({ barcodes: ['4780001'] })), status: 'awaiting_customer' }) : undefined))
    const wrapper = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id', ['picker'])
    usePickListStore().scan('4780001')
    await flushPromises()
    expect(wrapper.get('[data-test="weigh-pad"]').attributes('aria-modal')).toBe('true')
    expect(wrapper.get('[data-test="weigh-requested"]').text()).toBe('Soʻralgan 2 kg')
    expect(bodies).toEqual([])
  })

  it('the pad takes focus and Escape cancels it', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json(list()) : undefined))
    const wrapper = await weighOnPage([])
    expect(document.activeElement).toBe(wrapper.get('[data-test="weigh-display"]').element)
    await wrapper.get('[data-test="weigh-pad"]').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-test="weigh-pad"]').exists()).toBe(false)
    expect(bodies).toEqual([])
  })

  it('the queue badges orders waiting for the customer', async () => {
    const row = (id: string, status: string) => ({ id, number: 7, placed_at: '2026-11-19T09:30:00Z', customer_first_name: 'Zara', item_count: 2, picked_count: 1, status, picker: { id: 'u1', name: 'ali' } })
    stub((url) => (url === '/api/staff/picking/queue' ? json({ items: [row('o1', 'awaiting_customer'), row('o2', 'picking')] }) : undefined))
    const wrapper = await mountAt(PickQueuePage, '/staff/picking', '/staff/picking', ['picker'])
    const rows = wrapper.findAll('[data-test="pick-queue-row"]')
    expect(rows).toHaveLength(2)
    expect(wrapper.findAll('[data-test="pick-queue-awaiting"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="pick-queue-awaiting"]').text()).toBe('Mijoz javobini kutmoqda')
  })

  it.each(['uz', 'ru', 'en'])('error codes have %s text', (locale) => {
    const i18n = createI18n({ legacy: false, locale, messages })
    for (const code of ['picking.stock_negative', 'approval.not_found', 'approval.not_pending', 'picking.awaiting_customer']) {
      const text = translateErrorCode(i18n.global.t, code)
      expect(text).not.toMatch(/^[a-z_.]+$/)
      expect(text).not.toBe(translateErrorCode(i18n.global.t, 'unknown'))
      expect(text.length).toBeGreaterThan(3)
    }
  })
})
