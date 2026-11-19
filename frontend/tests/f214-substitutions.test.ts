// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import PickListPage from '../src/ui/staff/picking/PickListPage.vue'
import CustomerOrderPage from '../src/ui/customer/orders/OrderPage.vue'



import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { queueKey, usePickListStore } from '../src/core/stores/picking'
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

function line(overrides: Partial<PickLine> = {}): PickLine {
  return { id: 'm', product_id: 'p-m', name_uz: 'Sut', name_ru: 'Молоко', unit: 'piece', step: '1', is_weighed: false, requested_qty: '1', picked_qty: null, status: 'pending', shelf_location: 'B-1', zone: 'B', barcodes: [], unit_price: 9000, line_total: 9000, weight_approval: null, request: null, ...overrides }
}
function listWith(policy: string, lines: PickLine[] = [line()]) {
  return { ...list(lines[0]), substitution_policy: policy, lines }
}
const kefir = { id: 'p-k', name_uz: 'Kefir', name_ru: 'Кефир', unit: 'piece', step: '1', is_weighed: false, price: 8000, active: true, photo: null }
const asked = (expires: string) => line({ request: { id: 'r1', kind: 'substitute', proposed_qty: '2', proposed_line_total: 16000, expires_at: expires, substitute: { product_id: 'p-k', name_uz: 'Kefir', name_ru: 'Кефир', unit: 'piece', qty: '2', price: 8000, line_total: 16000 } } })

async function openSheet(policy: string, handler: (url: string, init?: RequestInit) => Response | undefined = () => undefined) {
  stub((url, init) => handler(url, init) ?? (url === '/api/staff/picking/orders/o1' ? json(listWith(policy)) : undefined))
  const wrapper = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id', ['picker'])
  await wrapper.get('[data-test="pick-not-found"]').trigger('click')
  return wrapper
}

describe('picker Topilmadi sheet', () => {
  it.each([
    ['call_me', true],
    ['best_match', true],
    ['no_substitute', false]
  ])('policy %s offers substitute: %s', async (policy, offers) => {
    const wrapper = await openSheet(policy)
    expect(wrapper.get('[data-test="sub-out"]').text()).toBe('Tugagan deb belgilash')
    expect(wrapper.find('[data-test="sub-offer"]').exists()).toBe(offers)
    expect(wrapper.get('[data-test="pick-policy"]').text()).toBe(messages.uz.picking.policy[policy as 'call_me'])
  })

  it('marking out posts the action and shows the line as out', async () => {
    const wrapper = await openSheet('call_me', (url) => (url.endsWith('/items/m/out') ? json(line({ status: 'out', line_total: 0 })) : undefined))
    await wrapper.get('[data-test="sub-out"]').trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/staff/picking/orders/o1/items/m/out', body: { client_action_id: expect.any(String) } }])
    expect(wrapper.find('[data-test="sub-sheet"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pick-out"]').text()).toBe('Tugagan')
    expect(wrapper.find('[data-test="pick-not-found"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-check"]').exists()).toBe(false)
  })

  it('best_match: search, choose, submit and the substitute applies immediately', async () => {
    let applied = false
    const wrapper = await openSheet('best_match', (url) => {
      if (url.startsWith('/api/staff/products?')) return json({ items: [kefir, { ...kefir, id: 'p-m', name_uz: 'Sut' }] })
      if (url.endsWith('/items/m/substitute')) {
        applied = true
        return json(line({ status: 'substituted', line_total: 0 }))
      }
      if (url === '/api/staff/picking/orders/o1' && applied) return json(listWith('best_match', [line({ status: 'substituted', line_total: 0 }), line({ id: 'n', product_id: 'p-k', name_uz: 'Kefir', status: 'picked', picked_qty: '2', substitute_for: 'm' })]))
      return undefined
    })
    await wrapper.get('[data-test="sub-offer"]').trigger('click')
    await wrapper.get('[data-test="sub-search"]').setValue('kef')
    await flushPromises()
    const results = wrapper.findAll('[data-test="sub-result"]')
    expect(results.map((r) => r.text())).toEqual(['Kefir'])
    await results[0]?.trigger('click')
    await wrapper.get('[aria-label="+"], [data-test="sub-qty"] button:last-of-type').trigger('click')
    await wrapper.get('[data-test="sub-submit"]').trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/staff/picking/orders/o1/items/m/substitute', body: { product_id: 'p-k', qty: '2', client_action_id: expect.any(String) } }])
    expect(wrapper.get('[data-test="pick-substituted"]').text()).toBe('Almashtirildi')
    expect(wrapper.get('[data-test="pick-substitute-of"]').text()).toBe('Oʻrniga: Sut')
  })

  it('search with no results shows the empty state', async () => {
    const wrapper = await openSheet('call_me', (url) => (url.startsWith('/api/staff/products?') ? json({ items: [] }) : undefined))
    await wrapper.get('[data-test="sub-offer"]').trigger('click')
    await wrapper.get('[data-test="sub-search"]').setValue('zzz')
    await flushPromises()
    expect(wrapper.get('[data-test="sub-search-empty"]').text()).toBe('Mahsulot topilmadi.')
  })

  it('a refused substitute shows the error and resyncs the line', async () => {
    const wrapper = await openSheet('call_me', (url) => {
      if (url.startsWith('/api/staff/products?')) return json({ items: [kefir] })
      if (url.endsWith('/substitute')) return fail('picking.substitute_in_order', 409)
      return undefined
    })
    await wrapper.get('[data-test="sub-offer"]').trigger('click')
    await wrapper.get('[data-test="sub-search"]').setValue('kef')
    await flushPromises()
    await wrapper.get('[data-test="sub-result"]').trigger('click')
    await wrapper.get('[data-test="sub-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="pick-error"]').text()).toBe('Bu mahsulot buyurtmada bor.')
    expect(wrapper.find('[data-test="pick-sub-pending"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-not-found"]').exists()).toBe(true)
  })
})

describe('call_me pending row', () => {
  afterEach(() => vi.useRealTimers())
  it('shows the substitute name and a live countdown that stops on unmount', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    vi.setSystemTime(new Date('2026-11-19T10:00:00Z'))
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json(listWith('call_me', [asked('2026-11-19T10:03:42Z')])) : undefined))
    const wrapper = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id', ['picker'])
    const row = wrapper.get('[data-test="pick-sub-pending"]')
    expect(row.text()).toContain('Mijozdan soʻraldi: oʻrniga «Kefir» — javob kutilmoqda')
    expect(row.get('[data-test="countdown"]').text()).toBe('3:42')
    vi.advanceTimersByTime(1000)
    await flushPromises()
    expect(wrapper.get('[data-test="countdown"]').text()).toBe('3:41')
    expect(wrapper.get('[data-test="pick-check"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="pick-not-found"]').exists()).toBe(false)
    wrapper.unmount()
    mounted.length = 0
    expect(vi.getTimerCount()).toBe(0)
  })
})

describe('offline queue', () => {
  it('stores out and substitute actions and replays them in order', async () => {
    setOnline(false)
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json(listWith('call_me', [line(), line({ id: 'x', product_id: 'p-x', name_uz: 'Non' })])) : undefined))
    await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id', ['picker'])
    const store = usePickListStore()
    store.markOut('x')
    store.substitute('m', 'p-k', '1')
    const stored = JSON.parse(localStorage.getItem(queueKey('u1', 'o1')) ?? '[]') as { id: string; kind: string }[]
    expect(stored.map((a) => a.kind)).toEqual(['out', 'sub'])
    stub((url) => {
      if (url.endsWith('/items/x/out')) return json(line({ id: 'x', status: 'out' }))
      if (url.endsWith('/items/m/substitute')) return json(asked('2026-11-19T10:05:00Z'))
      if (url === '/api/staff/picking/orders/o1') return json(listWith('call_me', [asked('2026-11-19T10:05:00Z'), line({ id: 'x', status: 'out' })]))
      return undefined
    })
    setOnline(true)
    window.dispatchEvent(new Event('online'))
    await flushPromises()
    expect(bodies).toEqual([
      { url: '/api/staff/picking/orders/o1/items/x/out', body: { client_action_id: stored[0]?.id } },
      { url: '/api/staff/picking/orders/o1/items/m/substitute', body: { product_id: 'p-k', qty: '1', client_action_id: stored[1]?.id } }
    ])
    expect(store.pendingCount).toBe(0)
  })
})

function customerOrder(items: unknown[], status = 'awaiting_customer') {
  return {
    id: 'o1', number: 7, status, placed_at: '2026-11-19T09:30:00Z', version: '1', timeline: [], substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
    address: { lat: '0', lng: '0', landmark: 'Bozor', street: null, house: null, phone: '+998901234567', label: null }, delivery_zone_name: null,
    subtotal: 9000, delivery_fee: 5000, total: 14000, note: null, items
  }
}
const askedItem = { id: 'i1', product_id: 'p1', name_uz: 'Sut', name_ru: 'Молоко', unit: 'piece', requested_qty: '1', unit_price: 9000, line_total: 9000, status: 'pending', picked_qty: null, weight_approval: null, substitute_for: null, request: { id: 'r1', kind: 'substitute', proposed_qty: '2', proposed_line_total: 16000, expires_at: '2099-01-01T00:00:00Z', substitute: { product_id: 'p-k', name_uz: 'Kefir', name_ru: 'Кефир', unit: 'piece', qty: '2', price: 8000, line_total: 16000 } } }

describe('customer substitute card', () => {
  it.each([
    ['approve', 'substitute-approve'],
    ['reject', 'substitute-reject']
  ])('%s sends the decision and the card goes away', async (decision, button) => {
    const after = decision === 'approve'
      ? [{ ...askedItem, status: 'substituted', line_total: 0, request: null }, { ...askedItem, id: 'i2', product_id: 'p-k', name_uz: 'Kefir', status: 'picked', line_total: 16000, request: null, substitute_for: 'i1' }]
      : [{ ...askedItem, status: 'out', line_total: 0, request: null }]
    stub((url, init) => {
      if (init?.method === 'POST') return json(customerOrder(after, 'picking'))
      if (url.startsWith('/api/orders/o1/status')) return json({ status: 'awaiting_customer', version: '1', changed: false })
      return json(customerOrder([askedItem]))
    })
    const wrapper = await mountAt(CustomerOrderPage, '/orders/o1', '/orders/:id', [])
    const card = wrapper.get('[data-test="order-substitute"]')
    expect(card.get('[data-test="substitute-original"]').text()).toBe('Buyurtmangiz: Sut')
    expect(card.get('[data-test="substitute-offer"]').text()).toBe('Oʻrniga: Kefir')
    expect(card.get('[data-test="substitute-qty"]').text()).toContain('2')
    expect(card.get('[data-test="substitute-price"]').text()).toContain('16 000')
    expect(card.find('[data-test="countdown"]').exists()).toBe(true)
    expect(card.get('[data-test="substitute-approve"]').text()).toBe('Roziman')
    expect(card.get('[data-test="substitute-reject"]').text()).toBe('Kerak emas')
    await card.get(`[data-test="${button}"]`).trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/orders/o1/approvals/r1', body: { decision } }])
    expect(wrapper.find('[data-test="order-substitute"]').exists()).toBe(false)
    if (decision === 'approve') {
      expect(wrapper.findAll('[data-test="order-item"]')).toHaveLength(1)
      expect(wrapper.get('[data-test="item-substituted"]').text()).toBe('Almashtirildi')
      expect(wrapper.get('[data-test="item-substitute"]').text()).toContain('Kefir')
    } else {
      expect(wrapper.get('[data-test="item-out"]').text()).toBe('Tugagan')
    }
  })

  it('a failed answer keeps the card', async () => {
    stub((url, init) => {
      if (init?.method === 'POST') return fail('approval.not_pending', 409)
      if (url.startsWith('/api/orders/o1/status')) return json({ status: 'awaiting_customer', version: '1', changed: false })
      return json(customerOrder([askedItem]))
    })
    const wrapper = await mountAt(CustomerOrderPage, '/orders/o1', '/orders/:id', [])
    await wrapper.get('[data-test="substitute-approve"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="approval-error"]').text()).toBe('Bu soʻrovga allaqachon javob berilgan.')
    expect(wrapper.get('[data-test="substitute-approve"]').attributes('disabled')).toBeUndefined()
  })
})
