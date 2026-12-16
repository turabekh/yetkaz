// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter, createWebHistory } from 'vue-router'
import { Quasar } from 'quasar'
import PickListPage from '../src/ui/staff/picking/PickListPage.vue'
import SlipPage from '../src/ui/staff/picking/SlipPage.vue'
import AdminOrderPage from '../src/ui/admin/orders/OrderPage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { usePackingStore } from '../src/core/stores/packing'
import { canPack, clampBags, isPrepaid } from '../src/core/domain/packing'
import type { Me } from '../src/core/api/types'
import type { PackingApi, PackingSlip, PickLine } from '../src/core/api/picking'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number, fields: Record<string, string> | null = null) => json({ code, message: code, fields }, status)

function line(overrides: Partial<PickLine> = {}): PickLine {
  return { id: 'm', product_id: 'p-m', name_uz: 'Sut', name_ru: 'Молоко', unit: 'piece', step: '1', is_weighed: false, requested_qty: '1', picked_qty: '1', status: 'picked', shelf_location: 'B-1', zone: 'B', barcodes: [], unit_price: 9000, line_total: 9000, weight_approval: null, request: null, ...overrides }
}
function list(lines: PickLine[], status = 'picking') {
  return { id: 'o1', number: 7, status, customer_first_name: 'Zara', placed_at: '2026-11-19T09:30:00Z', substitution_policy: 'call_me', note: null, picker: { id: 'u1', name: 'ali' }, progress: { done: lines.length, total: lines.length }, lines }
}
function slip(overrides: Partial<PackingSlip> = {}): PackingSlip {
  return {
    id: 'o1', number: 7, status: 'packed', placed_at: '2026-11-19T09:30:00Z', customer: { first_name: 'Zara', phone: '+998 90 123 45 67' },
    address: { landmark: 'Bozor yonida', street: 'Navoiy', house: '12', phone: null }, note: null,
    lines: [{ id: 'm', name_uz: 'Sut', name_ru: 'Молоко', unit: 'piece', requested_qty: '2.000', final_qty: '2.000', unit_price: 9000, line_total: 18000, status: 'picked', substitute_for_name: null, substitute_for_name_ru: null }],
    changes: [], original_subtotal: 18000, subtotal: 18000, delivery_fee: 10000, total: 28000, payment_method: 'cash', payment_status: 'unpaid',
    amount_to_collect: 28000, bag_count: 2, packed_at: '2026-11-19T10:05:00Z', packer_name: 'Ali', ...overrides
  }
}

const posts: { url: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []
function stub(handler: (url: string, init?: RequestInit) => Response | undefined) {
  posts.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') posts.push({ url, body: JSON.parse(String(init.body ?? '{}')) })
    return handler(url, init) ?? fail('internal', 500)
  }))
}
const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
const empty = { template: '<div data-test="other-page" />' }

async function mountAt(component: unknown, path: string, pattern: string, locale = 'uz') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles: ['picker'], locale, impersonator: null } as unknown as Me
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: pattern, component: empty },
      { path: '/staff/picking/:id/slip', name: 'staff-pick-slip', component: empty },
      { path: '/admin/orders', name: 'admin-orders', component: empty },
      { path: '/admin/orders/:id', name: 'admin-order', component: empty },
      { path: '/:rest(.*)*', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof PickListPage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => localStorage.clear())
afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

describe('pack rules', () => {
  it('allows packing only when every line is resolved, nothing is queued and the order is picking', () => {
    const cases: [PickLine[], number, string, boolean][] = [
      [[line(), line({ id: 'o', status: 'out' }), line({ id: 's', status: 'substituted' })], 0, 'picking', true],
      [[line(), line({ id: 'p', status: 'pending', picked_qty: null })], 0, 'picking', false],
      [[line({ request: { id: 'r', kind: 'substitute', proposed_qty: '1', proposed_line_total: 0 } })], 0, 'picking', false],
      [[line({ weight_approval: 'pending' })], 0, 'picking', false],
      [[line()], 1, 'picking', false],
      [[line()], 0, 'awaiting_customer', false],
      [[], 0, 'picking', false],
      [[line({ id: 'o', status: 'out' })], 0, 'picking', false],
      [[line({ id: 'o', status: 'out' }), line({ id: 's', status: 'substituted' })], 0, 'picking', false]
    ]
    for (const [lines, pending, status, expected] of cases) expect(canPack(lines, pending, status)).toBe(expected)
  })

  it('clamps bag counts to 1..20', () => {
    expect([0, 1, 7, 20, 21, Number.NaN].map(clampBags)).toEqual([1, 1, 7, 20, 20, 1])
  })
})

describe('pick list pack button', () => {
  it('stays disabled while a line is pending and shows how many are left', async () => {
    stub((url) => (url.endsWith('/orders/o1') ? json(list([line(), line({ id: 'p', status: 'pending', picked_qty: null })])) : undefined))
    const { wrapper } = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id')
    const done = wrapper.get('[data-test="pick-done"]')
    expect(done.attributes('disabled')).toBeDefined()
    expect(done.text()).toContain('Yigʻildi · yana 1 ta qoldi')
    await done.trigger('click')
    expect(wrapper.find('[data-test="bag-sheet"]').exists()).toBe(false)
  })

  it('opens the bag sheet with default 1, bounded at 20, and navigates to the slip after packing', async () => {
    stub((url) => {
      if (url.endsWith('/orders/o1')) return json(list([line(), line({ id: 'o', status: 'out' })]))
      if (url.endsWith('/orders/o1/pack')) return json(slip())
      return undefined
    })
    const { wrapper, router } = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id')
    const done = wrapper.get('[data-test="pick-done"]')
    expect(done.attributes('disabled')).toBeUndefined()
    expect(done.text()).toBe('Qadoqlash va joʻnatish')
    await done.trigger('click')
    const sheet = wrapper.get('[data-test="bag-sheet"]')
    expect(sheet.attributes('role')).toBe('dialog')
    expect(sheet.attributes('aria-modal')).toBe('true')
    expect(sheet.text()).toContain('1 ta')
    expect(sheet.get('[data-test="decrease"]').attributes('disabled')).toBeDefined()
    expect(sheet.get('[data-test="decrease"]').attributes('aria-label')).toBe('Kamaytirish')
    expect(sheet.get('[data-test="decrease"] q-icon-stub').attributes('name')).toBe('o_remove')
    await sheet.get('[data-test="decrease"]').trigger('click')
    expect(sheet.text()).toContain('1 ta')
    for (let i = 0; i < 25; i += 1) await wrapper.get('[data-test="increase"]').trigger('click')
    expect(wrapper.get('[data-test="bag-sheet"]').text()).toContain('20 ta')
    expect(wrapper.get('[data-test="increase"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="bag-submit"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([{ url: '/api/staff/picking/orders/o1/pack', body: { bag_count: 20 } }])
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking/o1/slip')
  })

  it('closes the bag sheet on Escape', async () => {
    stub((url) => (url.endsWith('/orders/o1') ? json(list([line()])) : undefined))
    const { wrapper } = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id')
    await wrapper.get('[data-test="pick-done"]').trigger('click')
    await wrapper.get('[data-test="bag-sheet"]').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-test="bag-sheet"]').exists()).toBe(false)
  })

  it('highlights the lines the server reports unresolved and stays on the pick list', async () => {
    stub((url) => {
      if (url.endsWith('/orders/o1')) return json(list([line(), line({ id: 'x', name_uz: 'Non' })]))
      if (url.endsWith('/orders/o1/pack')) return fail('picking.lines_unresolved', 409, { x: 'pending' })
      return undefined
    })
    const { wrapper, router } = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id')
    await wrapper.get('[data-test="pick-done"]').trigger('click')
    await wrapper.get('[data-test="bag-submit"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking/o1')
    expect(wrapper.find('[data-test="bag-sheet"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pack-error"]').text()).toBe('Hamma qatorlar yopilmagan.')
    const rows = wrapper.findAll('[data-test="pick-line"]')
    const flagged = rows.filter((row) => row.find('[data-test="pick-unresolved"]').exists())
    expect(flagged).toHaveLength(1)
    expect(flagged[0]?.text()).toContain('Non')
    expect(flagged[0]?.classes()).toContain('pick__row--unresolved')
  })
})

describe('packing store', () => {
  it('ignores a pack response that lands after the user signed out', async () => {
    setActivePinia(createPinia())
    const store = usePackingStore()
    let resolve: (value: PackingSlip) => void = () => undefined
    const client = { pack: () => new Promise<PackingSlip>((r) => { resolve = r }), slip: vi.fn() } as unknown as PackingApi
    const pending = store.pack('o1', 2, client)
    store.resetForSession()
    resolve(slip())
    expect(await pending).toBeNull()
    expect(store.slip).toBeNull()
    expect(store.packing).toBe(false)
  })

  it('keeps the newest slip when an older load resolves last', async () => {
    setActivePinia(createPinia())
    const store = usePackingStore()
    const resolvers: ((value: PackingSlip) => void)[] = []
    const client = { pack: vi.fn(), slip: () => new Promise<PackingSlip>((r) => resolvers.push(r)) } as unknown as PackingApi
    const first = store.loadSlip('o1', client)
    const second = store.loadSlip('o1', client)
    resolvers[1]?.(slip({ bag_count: 3 }))
    resolvers[0]?.(slip({ bag_count: 1 }))
    await Promise.all([first, second])
    expect(store.slip?.bag_count).toBe(3)
  })
})

describe('slip page', () => {
  it('renders a cash slip with customer, address, bags, lines, totals and the amount to collect', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip()) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    expect(wrapper.get('[data-test="slip-title"]').text()).toBe('Qadoqlash varaqasi № 7')
    expect(wrapper.get('[data-test="slip-customer"]').text()).toContain('Zara')
    expect(wrapper.get('[data-test="slip-phone"]').attributes('href')).toBe('tel:+998901234567')
    expect(wrapper.get('[data-test="slip-landmark"]').text()).toBe('Moʻljal: Bozor yonida')
    expect(wrapper.get('[data-test="slip-street"]').text()).toBe('Navoiy, 12')
    expect(wrapper.get('[data-test="slip-bags"]').text()).toBe('2 ta paket')
    expect(wrapper.findAll('[data-test="slip-line"]')).toHaveLength(1)
    const items = wrapper.get('[data-test="slip-items"]')
    expect(items.element.tagName).toBe('DETAILS')
    expect((items.element as HTMLDetailsElement).open).toBe(false)
    expect(items.get('[data-test="slip-items-summary"]').text()).toBe('1 ta mahsulot')
    expect(items.find('[data-test="slip-line"]').exists()).toBe(true)
    window.dispatchEvent(new Event('beforeprint'))
    await flushPromises()
    expect((items.element as HTMLDetailsElement).open).toBe(true)
    window.dispatchEvent(new Event('afterprint'))
    await flushPromises()
    expect((items.element as HTMLDetailsElement).open).toBe(false)
    expect(wrapper.get('[data-test="slip-line-qty"]').text()).toBe('2 dona × 9 000 soʻm')
    expect(wrapper.find('[data-test="slip-changes"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="slip-original"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="slip-total"]').text()).toContain('28 000')
    expect(wrapper.get('[data-test="slip-collect"]').text()).toContain('Undirish kerak')
    expect(wrapper.get('[data-test="slip-collect-amount"]').text()).toContain('28 000')
    expect(wrapper.get('[data-test="slip-payment"]').text()).toBe('Toʻlov: Naqd')
    expect(wrapper.get('[data-test="slip-packed"]').text()).toBe('Qadoqladi: Ali · 19/11/2026, 15:05')
  })

  it('shows Paid instead of an amount for a paid transfer', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip({ payment_method: 'transfer', payment_status: 'paid', amount_to_collect: 0 })) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    expect(wrapper.get('[data-test="slip-paid"]').text()).toBe('Toʻlangan')
    expect(wrapper.find('[data-test="slip-collect-amount"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="slip-payment"]').text()).toBe('Toʻlov: Karta oʻtkazmasi')
  })

  it('shows Paid instead of an amount for a fully paid Click order', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip({ payment_method: 'click', payment_status: 'paid', amount_to_collect: 0 })) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    expect(wrapper.get('[data-test="slip-paid"]').text()).toBe('Toʻlangan')
    expect(wrapper.find('[data-test="slip-collect-amount"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Undirish kerak')
  })

  it('treats paid transfer and paid Click as prepaid, nothing else', () => {
    expect(isPrepaid({ payment_method: 'click', payment_status: 'paid' })).toBe(true)
    expect(isPrepaid({ payment_method: 'transfer', payment_status: 'paid' })).toBe(true)
    expect(isPrepaid({ payment_method: 'click', payment_status: 'unpaid' })).toBe(false)
    expect(isPrepaid({ payment_method: 'cash', payment_status: 'paid' })).toBe(false)
  })

  it('lists changes and the original subtotal when the order changed', async () => {
    const changed = slip({
      lines: [
        { id: 'a', name_uz: 'Olma', name_ru: 'Яблоки', unit: 'kg', requested_qty: '2.000', final_qty: '2.150', unit_price: 12000, line_total: 25800, status: 'picked', substitute_for_name: null, substitute_for_name_ru: null },
        { id: 'k', name_uz: 'Kefir', name_ru: 'Кефир', unit: 'piece', requested_qty: '1.000', final_qty: '1.000', unit_price: 8000, line_total: 8000, status: 'picked', substitute_for_name: 'Sut', substitute_for_name_ru: 'Молоко' },
        { id: 'n', name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece', requested_qty: '1.000', final_qty: '0.000', unit_price: 4000, line_total: 0, status: 'out', substitute_for_name: null, substitute_for_name_ru: null }
      ],
      changes: [
        { kind: 'weight', item_id: 'a', name: 'Olma', name_ru: 'Яблоки', unit: 'kg', from_qty: '2.000', to_qty: '2.150', substitute_name: null, substitute_name_ru: null, detail: null },
        { kind: 'substituted', item_id: 's', name: 'Sut', name_ru: 'Молоко', unit: 'piece', from_qty: null, to_qty: null, substitute_name: 'Kefir', substitute_name_ru: 'Кефир', detail: null },
        { kind: 'out', item_id: 'n', name: 'Non', name_ru: 'Хлеб', unit: 'piece', from_qty: null, to_qty: null, substitute_name: null, substitute_name_ru: null, detail: null }
      ],
      original_subtotal: 41000, subtotal: 33800, total: 43800, amount_to_collect: 43800
    })
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(changed) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    expect(wrapper.findAll('[data-test="slip-change"]').map((item) => item.text())).toEqual(['Olma: 2 kg → 2,15 kg', 'Sut oʻrniga Kefir', 'Non — tugagan, olib tashlandi'])
    expect(wrapper.get('[data-test="slip-line-sub"]').text()).toBe('«Sut» oʻrniga')
    expect(wrapper.get('[data-test="slip-line-out"]').text()).toBe('Tugagan')
    expect(wrapper.get('[data-test="slip-original"]').text()).toContain('41 000')
    expect(wrapper.get('[data-test="slip-subtotal"]').text()).toContain('33 800')
  })

  it('prints through window.print', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip()) : undefined))
    const print = vi.fn()
    vi.stubGlobal('print', print)
    window.print = print
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    await wrapper.get('[data-test="slip-print"]').trigger('click')
    expect(print).toHaveBeenCalledTimes(1)
  })

  it('shows the error and a retry when the slip fails to load', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? fail('picking.order_not_found', 404) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    expect(wrapper.get('[data-test="slip-error"]').text()).toContain('Buyurtma topilmadi.')
    expect(wrapper.find('[data-test="slip"]').exists()).toBe(false)
  })
})

describe('packing fixes', () => {
  it('translates nothing_to_pack and points to cancelling the order', async () => {
    stub((url) => {
      if (url.endsWith('/orders/o1')) return json(list([line(), line({ id: 'x', name_uz: 'Non' })]))
      if (url.endsWith('/orders/o1/pack')) return fail('picking.nothing_to_pack', 409)
      return undefined
    })
    const { wrapper, router } = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id')
    await wrapper.get('[data-test="pick-done"]').trigger('click')
    await wrapper.get('[data-test="bag-submit"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking/o1')
    expect(wrapper.get('[data-test="pack-error"]').text()).toBe('Hech narsa yigʻilmadi. Buyurtmani bekor qiling.')
    expect(messages.ru.errors.picking.nothing_to_pack).toBe('Ничего не собрано. Отмените заказ.')
    expect(messages.en.errors.picking.nothing_to_pack).toBe('Nothing was picked. Cancel the order instead.')
  })

  it('offers closing the order instead of packing when every line is out', async () => {
    stub((url) => (url.endsWith('/orders/o1') ? json(list([line({ status: 'out' }), line({ id: 'o', status: 'out' })])) : undefined))
    const { wrapper } = await mountAt(PickListPage, '/staff/picking/o1', '/staff/picking/:id')
    expect(wrapper.find('[data-test="pick-done"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-close-empty"]').exists()).toBe(true)
  })

  it('marks the body for print while the slip is mounted so the staff header and top padding are dropped', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip()) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    expect(document.body.classList.contains('slip-print')).toBe(true)
    wrapper.unmount()
    mounted.splice(mounted.indexOf(wrapper), 1)
    expect(document.body.classList.contains('slip-print')).toBe(false)
  })

  it('labels a substituted original line instead of showing its quantity and hides the original subtotal when it is null', async () => {
    const replaced = slip({
      lines: [
        { id: 's', name_uz: 'Sut', name_ru: 'Молоко', unit: 'kg', requested_qty: '1.000', final_qty: '0.000', unit_price: 9000, line_total: 0, status: 'substituted', substitute_for_name: null, substitute_for_name_ru: null },
        { id: 'k', name_uz: 'Kefir', name_ru: 'Кефир', unit: 'piece', requested_qty: '1.000', final_qty: '1.000', unit_price: 8000, line_total: 8000, status: 'picked', substitute_for_name: 'Sut', substitute_for_name_ru: 'Молоко' }
      ],
      original_subtotal: null, subtotal: 8000
    })
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(replaced) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    const rows = wrapper.findAll('[data-test="slip-line"]')
    expect(rows[0]?.get('[data-test="slip-line-replaced"]').text()).toBe('Almashtirildi')
    expect(rows[0]?.find('[data-test="slip-line-qty"]').exists()).toBe(false)
    expect(rows[1]?.get('[data-test="slip-line-qty"]').text()).toBe('1 dona × 8 000 soʻm')
    expect(wrapper.find('[data-test="slip-original"]').exists()).toBe(false)
  })

  it('goes back in history when there is a previous page', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip()) : undefined))
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({ history: createWebHistory(), routes: [{ path: '/staff/picking/:id/slip', component: empty }, { path: '/:rest(.*)*', component: empty }] })
    await router.push('/admin/orders/o1?tab=items')
    await router.push('/staff/picking/o1/slip')
    const wrapper = mount(SlipPage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
    mounted.push(wrapper)
    await flushPromises()
    expect(router.options.history.state.back).toBe('/admin/orders/o1?tab=items')
    const back = vi.spyOn(router, 'back').mockImplementation(() => undefined)
    const push = vi.spyOn(router, 'push')
    await wrapper.get('[data-test="slip-back"]').trigger('click')
    expect(back).toHaveBeenCalledTimes(1)
    expect(push).not.toHaveBeenCalled()
  })

  it('falls back to the admin order or the orders screen when opened directly', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip()) : undefined))
    const admin = await mountAt(SlipPage, '/staff/picking/o1/slip?from=admin', '/staff/picking/:id/slip')
    await admin.wrapper.get('[data-test="slip-back"]').trigger('click')
    await flushPromises()
    expect(admin.router.currentRoute.value.fullPath).toBe('/admin/orders/o1')
    const picker = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    await picker.wrapper.get('[data-test="slip-back"]').trigger('click')
    await flushPromises()
    expect(picker.router.currentRoute.value.fullPath).toBe('/staff/picking')
  })
})

describe('admin order packing section', () => {
  const detail = (packing: PackingSlip | null) => ({
    id: 'o1', number: 7, status: 'packed', placed_at: '2026-11-19T05:30:00Z', source: 'catalog', customer: { id: 'c1', name: 'Zara', phone: '+998901234567' },
    substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid', address: { lat: null, lng: null, landmark: null, street: 'Navoiy', house: '12', phone: null, label: null },
    delivery_zone_id: null, delivery_zone_name: null, subtotal: 18000, delivery_fee: 10000, total: 28000, note: null, items: [], events: [], allowed_events: [], packing
  })

  it('shows bags, packer and a link to the slip once packed', async () => {
    stub((url) => (url === '/api/admin/orders/o1' ? json(detail(slip())) : undefined))
    const { wrapper } = await mountAt(AdminOrderPage, '/admin/orders/o1', '/admin/orders/:id', 'en')
    expect(wrapper.get('[data-test="order-packing-bags"]').text()).toBe('2 bags')
    expect(wrapper.get('[data-test="order-packing-by"]').text()).toBe('Packed by Ali')
    expect(wrapper.get('[data-test="order-packing-slip"]').attributes('href')).toBe('/staff/picking/o1/slip?from=admin')
  })

  it('has no packing section before packing', async () => {
    stub((url) => (url === '/api/admin/orders/o1' ? json(detail(null)) : undefined))
    const { wrapper } = await mountAt(AdminOrderPage, '/admin/orders/o1', '/admin/orders/:id', 'en')
    expect(wrapper.find('[data-test="order-packing"]').exists()).toBe(false)
  })
})

describe('slip page short picks', () => {
  it('names a line picked with less than requested among the changes', async () => {
    const change = { kind: 'short' as const, item_id: 'm', name: 'Sut', name_ru: 'Молоко', unit: 'piece' as const, from_qty: '5.000', to_qty: '2.000', substitute_name: null, substitute_name_ru: null, detail: null }
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip({ changes: [change] })) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', '/staff/picking/:id/slip')
    expect(wrapper.get('[data-test="slip-changes"]').text()).toContain('Sut: 5 dona soʻralgan, 2 dona bor edi')
  })
})
