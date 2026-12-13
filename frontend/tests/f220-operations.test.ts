// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import OperationsPage from '../src/ui/staff/operations/OperationsPage.vue'
import StaffHomePage from '../src/ui/staff/StaffHomePage.vue'
import { messages } from '../src/core/i18n'
import { routes } from '../src/router/routes'
import { hasAnyRole, operationsRoles } from '../src/core/auth/access'
import { useSessionStore } from '../src/core/stores/session'
import { useOperationsStore } from '../src/core/stores/operations'
import { firstBusyStatus, flagLook, newConfirmedIds, startPolling, transferRowFor, type PollTarget } from '../src/core/domain/operations'
import { slipBackTarget } from '../src/core/domain/packing'
import { boardStatuses, type Board, type BoardCard, type BoardStatus, type OperationsApi } from '../src/core/api/operations'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const card = (overrides: Partial<BoardCard> = {}): BoardCard => ({
  id: 'o1', number: 1042, status: 'confirmed', placed_at: '2026-11-19T05:00:00Z', status_since: '2026-11-19T05:07:00Z', age_minutes: 12, status_minutes: 5,
  customer: { first_name: 'Zara', phone: '+998 90 123 45 67' }, landmark: 'Bozor yonida', total: 68000, payment_method: 'cash', amount_due: 68000,
  payment_status: 'unpaid', picker: null, courier: null, pending_requests: 0, flags: [], ...overrides
})

function board(cards: BoardCard[], version = 'v1', generated_at = '2026-11-19T05:12:00Z'): Board {
  return {
    version, generated_at, thresholds: { late_minutes: 45, stuck_minutes: 20 }, summary: { delivered_today: 3, cancelled_today: 1 },
    columns: boardStatuses.map((status: BoardStatus) => {
      const items = cards.filter((item) => item.status === status)
      return { status, count: items.length, cards: items }
    })
  }
}

const orderDetail = {
  id: 'o3', number: 1044, status: 'packed', placed_at: '2026-11-19T05:30:00Z', source: 'catalog', customer: { id: 'c1', name: 'Sam', phone: '+998 90 123 45 67' },
  substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
  address: { lat: null, lng: null, landmark: 'Bazaar', street: null, house: null, phone: '+998901234567', label: null },
  delivery_zone_id: null, delivery_zone_name: null, subtotal: 50000, delivery_fee: 0, total: 50000, note: null, items: [],
  events: [{ id: 'e1', at: '2026-11-19T05:30:00Z', from: null, to: 'confirmed', event: 'place', actor: null, note: null }],
  allowed_events: ['cancel'], payments: [], delivery: null, amount_paid: 0, amount_due: 50000
}

type Handler = (url: string, init?: RequestInit) => Response | undefined
const calls: { url: string; method: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []

function stubApi(handler: Handler) {
  calls.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, method: init?.method ?? 'GET', body: init?.body ? JSON.parse(String(init.body)) : null })
    return handler(url, init) ?? json({ code: 'internal', message: 'x', fields: null }, 500)
  }))
}

async function mountPage(roles: string[] = ['operator'], component: unknown = OperationsPage) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const empty = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/admin/orders', name: 'admin-orders', component: empty }, { path: '/staff/picking/:id/slip', name: 'staff-pick-slip', component: empty }, { path: '/:p(.*)*', component: empty }] })
  await router.push('/staff/operations')
  const wrapper = mount(component as typeof OperationsPage, {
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

describe('operations rules', () => {
  it('marks only newly appeared confirmed cards as fresh', () => {
    expect(newConfirmedIds(null, [card()])).toEqual([])
    expect(newConfirmedIds(['o1'], [card(), card({ id: 'o2' }), card({ id: 'o3', status: 'packed' })])).toEqual(['o2'])
  })
  it('builds a transfer row from a card', () => {
    expect(transferRowFor(card({ total: 68000, amount_due: 20000 }))).toMatchObject({ order_id: 'o1', amount_paid: 48000, amount_due: 20000 })
  })
  it('gates the page to operator, owner and admin', () => {
    const staff = routes.find((route) => route.path === '/staff')
    const page = staff?.children?.find((route) => route.path === 'operations')
    expect(page?.meta?.roles).toEqual(operationsRoles)
    expect(hasAnyRole(['operator'], operationsRoles)).toBe(true)
    expect(hasAnyRole(['picker'], operationsRoles)).toBe(false)
    expect(hasAnyRole(['courier'], operationsRoles)).toBe(false)
  })
  it('ignores an out-of-order board response', async () => {
    setActivePinia(createPinia())
    const store = useOperationsStore()
    let resolveFirst: (value: Board) => void = () => undefined
    const client = {
      board: vi.fn().mockImplementationOnce(() => new Promise<Board>((resolve) => { resolveFirst = resolve })).mockResolvedValueOnce(board([card({ id: 'new' })], 'v2')),
      version: vi.fn()
    } as unknown as OperationsApi
    const first = store.load(client)
    await store.load(client)
    resolveFirst(board([card({ id: 'old' })], 'v1'))
    await first
    expect(store.board?.version).toBe('v2')
  })
  it('opens on the first column that has orders until the user picks one', async () => {
    expect(firstBusyStatus([{ status: 'confirmed', cards: [] }, { status: 'packed', cards: [1] }], 'confirmed')).toBe('packed')
    expect(firstBusyStatus([{ status: 'confirmed', cards: [1] }, { status: 'packed', cards: [1] }], 'confirmed')).toBe('confirmed')
    expect(firstBusyStatus([{ status: 'confirmed', cards: [] }], 'confirmed')).toBe('confirmed')
    setActivePinia(createPinia())
    const store = useOperationsStore()
    const packed = { ...card(), status: 'packed' } as BoardCard
    await store.load({ board: () => Promise.resolve(board([packed])), version: vi.fn() } as unknown as OperationsApi)
    expect(store.selected).toBe('packed')
    store.resetForSession()
    store.select('confirmed')
    await store.load({ board: () => Promise.resolve(board([packed])), version: vi.fn() } as unknown as OperationsApi)
    expect(store.selected).toBe('confirmed')
  })

  it('clears the stale notice when a later version check succeeds without a change', async () => {
    setActivePinia(createPinia())
    const store = useOperationsStore()
    const version = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ version: 'v1' })
    const client = { board: () => Promise.resolve(board([card()])), version } as unknown as OperationsApi
    await store.load(client)
    await store.checkVersion(client)
    expect(store.refreshFailed).toBe(true)
    await store.checkVersion(client)
    expect(store.refreshFailed).toBe(false)
  })

  it('resets the board on sign-out so the next user sees nothing', async () => {
    setActivePinia(createPinia())
    const store = useOperationsStore()
    await store.load({ board: () => Promise.resolve(board([card()])), version: vi.fn() } as unknown as OperationsApi)
    store.resetForSession()
    expect(store.board).toBeNull()
    expect(store.state).toBe('idle')
  })
})

describe('polling', () => {
  function fakeTarget() {
    let hidden = false
    let listener: () => void = () => undefined
    const off = vi.fn()
    const target: PollTarget = { hidden: () => hidden, onVisibility: (fn) => { listener = fn; return off } }
    return { target, off, setHidden: (value: boolean) => { hidden = value; listener() } }
  }
  it('ticks every 10 s while visible, pauses while hidden, resumes with an immediate tick and stops', () => {
    vi.useFakeTimers()
    const tick = vi.fn()
    const fake = fakeTarget()
    const stop = startPolling(tick, 10000, fake.target)
    vi.advanceTimersByTime(20000)
    expect(tick).toHaveBeenCalledTimes(2)
    fake.setHidden(true)
    vi.advanceTimersByTime(30000)
    expect(tick).toHaveBeenCalledTimes(2)
    fake.setHidden(false)
    expect(tick).toHaveBeenCalledTimes(3)
    stop()
    vi.advanceTimersByTime(30000)
    expect(tick).toHaveBeenCalledTimes(3)
    expect(fake.off).toHaveBeenCalled()
  })
})

describe('operations page', () => {
  it('groups cards by status with counts, flags as words and a call link', async () => {
    stubApi((url) => url.endsWith('/staff/operations/board') ? json(board([
      card({ flags: ['late', 'transfer_unpaid'], payment_method: 'transfer', age_minutes: 50, placed_at: '2026-11-19T04:22:00Z' }),
      card({ id: 'o3', number: 1044, status: 'packed', courier: null, picker: { id: 'p', name: 'Ali' } })
    ])) : undefined)
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="chip-confirmed"]').text()).toBe('Tasdiqlangan (1)')
    expect(wrapper.find('[data-test="column-packed"] [data-test="column-count"]').text()).toBe('1 ta')
    expect(wrapper.find('[data-test="column-picking"] [data-test="column-empty"]').exists()).toBe(true)
    const first = wrapper.find('[data-test="card-o1"]')
    expect(first.find('[data-test="card-age"]').text()).toBe('50 daq')
    expect(first.find('[data-test="card-customer"]').text()).toBe('Zara')
    expect(first.find('[data-test="card-landmark"]').text()).toContain('Bozor yonida')
    expect(first.find('[data-test="flag-late"]').text()).toContain('Kechikmoqda')
    expect(first.find('[data-test="flag-transfer_unpaid"]').text()).toContain('Oʻtkazma toʻlanmagan')
    expect(first.find('[data-test="card-call"]').attributes('href')).toBe('tel:+998901234567')
    expect(first.find('[data-test="card-assign"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="card-o3"] [data-test="card-assign"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="card-o3"] [data-test="card-picker"]').text()).toContain('Ali')
  })

  it('shows the Click unpaid flag as a word with an icon', async () => {
    stubApi((url) => url.endsWith('/staff/operations/board') ? json(board([
      card({ flags: ['click_unpaid'], payment_method: 'click' })
    ])) : undefined)
    const wrapper = await mountPage()
    const flag = wrapper.find('[data-test="card-o1"] [data-test="flag-click_unpaid"]')
    expect(flag.text()).toContain('Click kutilmoqda')
    expect(flagLook('click_unpaid')).toEqual({ icon: 'o_hourglass_empty', tone: 'attention' })
  })

  it('shows the Payme unpaid flag as a word with an icon', async () => {
    stubApi((url) => url.endsWith('/staff/operations/board') ? json(board([
      card({ flags: ['payme_unpaid'], payment_method: 'payme' })
    ])) : undefined)
    const wrapper = await mountPage()
    const flag = wrapper.find('[data-test="card-o1"] [data-test="flag-payme_unpaid"]')
    expect(flag.text()).toContain('Payme kutilmoqda')
    expect(flagLook('payme_unpaid')).toEqual({ icon: 'o_hourglass_empty', tone: 'attention' })
  })

  it('switches the visible column with the phone chips', async () => {
    stubApi((url) => url.endsWith('/board') ? json(board([card()])) : undefined)
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="column-confirmed"]').classes()).toContain('ops__column--selected')
    await wrapper.find('[data-test="chip-packed"]').trigger('click')
    expect(wrapper.find('[data-test="column-packed"]').classes()).toContain('ops__column--selected')
    expect(wrapper.find('[data-test="column-confirmed"]').classes()).not.toContain('ops__column--selected')
    expect(wrapper.find('[data-test="chip-packed"]').attributes('aria-pressed')).toBe('true')
  })

  it('shows an error with retry when the board fails', async () => {
    stubApi(() => undefined)
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="ops-error"]').exists()).toBe(true)
  })

  it('marks a transfer received and refetches the board; a failed mark shows an error', async () => {
    let paid = false
    stubApi((url, init) => {
      if (url.endsWith('/payments/transfer') && init?.method === 'POST') {
        if (!paid) { paid = true; return json({ code: 'payment.amount_mismatch', message: 'x', fields: null }, 409) }
        return json({ id: 'pay1' })
      }
      if (url.endsWith('/awaiting-transfers')) return json({ items: [{ order_id: 'o1', number: 1042, placed_at: '', status: 'confirmed', total: 60000, amount_paid: 0, amount_due: 60000, customer: { id: '', name: 'Zara', phone: null }, age_seconds: 0 }] })
      if (url.endsWith('/board')) return json(board([card({ payment_method: 'transfer', amount_due: paid ? 60000 : 68000 })]))
      return undefined
    })
    const wrapper = await mountPage()
    await wrapper.find('[data-test="card-transfer"]').trigger('click')
    expect((wrapper.find('[data-test="card-transfer-amount"]').element as HTMLInputElement).value).toBe('68000')
    expect(wrapper.find('[data-test="card-transfer-note"]').exists()).toBe(true)
    await wrapper.find('[data-test="card-transfer-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="card-transfer-panel"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="card-transfer-changed"]').text()).toContain('60 000')
    expect((wrapper.find('[data-test="card-transfer-amount"]').element as HTMLInputElement).value).toBe('60000')
    const boardsBefore = calls.filter((call) => call.url.endsWith('/board')).length
    await wrapper.find('[data-test="card-transfer-confirm"]').trigger('click')
    await flushPromises()
    expect(calls.filter((call) => call.method === 'POST')[1]?.body).toEqual({ amount: 60000 })
    expect(wrapper.find('[data-test="card-transfer-panel"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="card-transfer-done"]').exists()).toBe(true)
    expect(calls.filter((call) => call.url.endsWith('/board')).length).toBeGreaterThan(boardsBefore)
  })

  it('opens the details drawer with the order actions and assign panel, and closes on Escape', async () => {
    stubApi((url) => {
      if (url.endsWith('/board')) return json(board([card({ id: 'o3', number: 1044, status: 'packed' })]))
      if (url.endsWith('/admin/orders/o3')) return json(orderDetail)
      if (url.includes('/couriers')) return json({ items: [{ id: 'k1', name: 'Sam', active_deliveries: 0, telegram_linked: true }] })
      return undefined
    })
    const wrapper = await mountPage()
    await wrapper.find('[data-test="card-assign"]').trigger('click')
    await flushPromises()
    const drawer = wrapper.find('[data-test="ops-drawer"]')
    expect(drawer.attributes('role')).toBe('dialog')
    expect(drawer.attributes('aria-modal')).toBe('true')
    expect(drawer.text()).toContain('Buyurtma № 1044')
    expect(drawer.find('[data-test="order-actions"]').exists()).toBe(true)
    expect(drawer.find('[data-test="assign-panel"]').exists()).toBe(true)
    expect(drawer.find('[data-test="order-back"]').exists()).toBe(false)
    await drawer.trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-test="ops-drawer"]').exists()).toBe(false)
  })

  it('keeps the drawer open across a board refetch and pulses a new confirmed card', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    let version = 'v1'
    stubApi((url) => {
      if (url.endsWith('/board/version')) return json({ version })
      if (url.endsWith('/board')) return json(version === 'v1' ? board([card({ id: 'o3', status: 'packed' })], 'v1') : board([card({ id: 'o3', status: 'packed' }), card({ id: 'o9', number: 1050 })], 'v2'))
      if (url.endsWith('/admin/orders/o3')) return json(orderDetail)
      if (url.includes('/couriers')) return json({ items: [] })
      return undefined
    })
    const wrapper = await mountPage()
    await wrapper.find('[data-test="card-details"]').trigger('click')
    await flushPromises()
    vi.advanceTimersByTime(10000)
    await flushPromises()
    expect(calls.filter((call) => call.url.endsWith('/board')).length).toBe(1)
    version = 'v2'
    vi.advanceTimersByTime(10000)
    await flushPromises()
    expect(calls.filter((call) => call.url.endsWith('/admin/orders/o3')).length).toBe(2)
    expect(calls.filter((call) => call.url.endsWith('/board')).length).toBe(2)
    expect(wrapper.find('[data-test="card-o9"]').classes()).toContain('ops-card--fresh')
    expect(wrapper.find('[data-test="card-o9"] [data-test="card-fresh"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="card-o3"]').classes()).not.toContain('ops-card--fresh')
    expect(wrapper.find('[data-test="ops-drawer"]').exists()).toBe(true)
  })

  it('moves ages and the late flag on the client clock with no data change, offset by server time', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    vi.setSystemTime(new Date('2026-11-19T05:02:00Z'))
    stubApi((url) => url.endsWith('/board/version') ? json({ version: 'v1' }) : url.endsWith('/board') ? json(board([card()])) : undefined)
    const wrapper = await mountPage()
    const age = () => wrapper.find('[data-test="card-o1"] [data-test="card-age"]')
    expect(age().text()).toBe('12 daq')
    expect(age().attributes('aria-label')).toBe('Buyurtma berilganiga 12 daqiqa')
    expect(wrapper.find('[data-test="card-o1"] [data-test="flag-late"]').exists()).toBe(false)
    vi.advanceTimersByTime(34 * 60000)
    await flushPromises()
    expect(age().text()).toBe('46 daq')
    expect(wrapper.find('[data-test="card-o1"] [data-test="card-status-age"]').text()).toBe('Holatda 39 daq')
    expect(wrapper.find('[data-test="card-o1"] [data-test="flag-late"]').text()).toContain('Kechikmoqda')
    expect(wrapper.find('[data-test="card-o1"] [data-test="flag-stuck"]').exists()).toBe(true)
    expect(calls.filter((call) => call.url.endsWith('/board')).length).toBe(1)
  })

  it('refetches the board when the Tashkent date changes', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    vi.setSystemTime(new Date('2026-11-19T18:59:20Z'))
    stubApi((url) => url.endsWith('/board/version') ? json({ version: 'v1' }) : url.endsWith('/board') ? json(board([], 'v1', '2026-11-19T18:59:20Z')) : undefined)
    await mountPage()
    vi.advanceTimersByTime(30000)
    await flushPromises()
    expect(calls.filter((call) => call.url.endsWith('/board')).length).toBe(1)
    vi.advanceTimersByTime(30000)
    await flushPromises()
    expect(calls.filter((call) => call.url.endsWith('/board')).length).toBe(2)
  })

  it('shows pending requests and links the drawer slip back to the board', async () => {
    stubApi((url) => {
      if (url.endsWith('/board')) return json(board([card({ id: 'o3', number: 1044, status: 'packed', pending_requests: 2 })]))
      if (url.endsWith('/admin/orders/o3')) return json({ ...orderDetail, packing: { bag_count: 1, packer_name: 'Ali', packed_at: '2026-11-19T05:40:00Z' } })
      if (url.includes('/couriers')) return json({ items: [] })
      return undefined
    })
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="card-o3"] [data-test="card-requests"]').text()).toContain('2')
    await wrapper.find('[data-test="card-details"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="order-packing-slip"]').attributes('href')).toContain('from=operations')
    expect(document.body.classList.contains('ops-scroll-lock')).toBe(true)
    await wrapper.find('[data-test="ops-drawer-close"]').trigger('click')
    expect(document.body.classList.contains('ops-scroll-lock')).toBe(false)
    expect(slipBackTarget('operations', 'o3')).toBe('/staff/operations')
    expect(slipBackTarget('admin', 'o3')).toEqual({ name: 'admin-order', params: { id: 'o3' } })
    expect(slipBackTarget(undefined, 'o3')).toBe('/staff/picking/o3')
  })

  it('closes an inner panel before the drawer, ignores Escape in a field and focuses the title when the card is gone', async () => {
    let gone = false
    stubApi((url) => {
      if (url.endsWith('/board')) return json(board(gone ? [] : [card({ id: 'o3', number: 1044, status: 'packed' })]))
      if (url.endsWith('/admin/orders/o3')) return json(orderDetail)
      if (url.includes('/couriers')) return json({ items: [] })
      return undefined
    })
    const wrapper = await mountPage()
    ;(wrapper.find('[data-test="card-details"]').element as HTMLElement).focus()
    await wrapper.find('[data-test="card-details"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="order-actions"] button').trigger('click')
    await flushPromises()
    const close = wrapper.find('[data-test="panel-close"]')
    expect(close.exists()).toBe(true)
    await wrapper.find('[data-test="ops-drawer"] textarea').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-test="panel-close"]').exists()).toBe(true)
    await wrapper.find('[data-test="ops-drawer"]').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-test="panel-close"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="ops-drawer"]').exists()).toBe(true)
    gone = true
    await useOperationsStore().load()
    await flushPromises()
    await wrapper.find('[data-test="ops-drawer"]').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[data-test="ops-drawer"]').exists()).toBe(false)
    expect(document.activeElement?.getAttribute('data-test')).toBe('ops-title')
  })

  it('stops polling after unmount', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    stubApi((url) => url.endsWith('/board/version') ? json({ version: 'v1' }) : url.endsWith('/board') ? json(board([])) : undefined)
    const wrapper = await mountPage()
    mounted.splice(0)
    wrapper.unmount()
    vi.advanceTimersByTime(30000)
    await flushPromises()
    expect(calls.filter((call) => call.url.endsWith('/version'))).toHaveLength(0)
  })

  it('shows the staff home tile only to operations roles', async () => {
    stubApi(() => undefined)
    const operator = await mountPage(['operator'], StaffHomePage)
    expect(operator.find('[data-test="tile-operations"]').exists()).toBe(true)
    const picker = await mountPage(['picker'], StaffHomePage)
    expect(picker.find('[data-test="tile-operations"]').exists()).toBe(false)
  })
})
