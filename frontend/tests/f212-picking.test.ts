// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import PickListPage from '../src/ui/staff/picking/PickListPage.vue'
import PickQueuePage from '../src/ui/staff/picking/PickQueuePage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { listKey, newActionId, queueKey, usePickListStore, usePickQueueStore } from '../src/core/stores/picking'
import StaffLayout from '../src/ui/staff/StaffLayout.vue'
import { groupByZone, sortQueue } from '../src/core/domain/picking'
import type { Me } from '../src/core/api/types'
import type { PickLine } from '../src/core/api/picking'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

function line(id: string, shelf: string, overrides: Partial<PickLine> = {}): PickLine {
  return {
    id, product_id: `p-${id}`, name_uz: `Mahsulot ${id}`, name_ru: `Товар ${id}`, unit: 'piece', step: '1.000', is_weighed: false,
    requested_qty: '2.000', picked_qty: null, status: 'pending', shelf_location: shelf, zone: shelf.split('-')[0] ?? null, barcodes: [`bc-${id}`], ...overrides
  }
}

function list() {
  return {
    id: 'o1', number: 1042, status: 'picking', customer_first_name: 'Zara', placed_at: '2026-11-19T09:30:00Z', substitution_policy: 'call_me', note: null,
    picker: { id: 'u1', name: 'ali' }, progress: { done: 0, total: 3 },
    lines: [line('a', 'A-2'), line('b', 'A-10', { is_weighed: true, unit: 'kg' }), line('c', 'B-1')]
  }
}

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response> | undefined
const calls: string[] = []
const mounted: { unmount: () => void }[] = []

function stubApi(handler: Handler = () => undefined) {
  calls.length = 0
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') calls.push(url)
    const handled = await handler(url, init)
    if (handled) return handled
    if (url === '/api/staff/picking/orders/o1') return json(list())
    const pick = /\/items\/(\w+)\/(pick|unpick)$/.exec(url)
    if (pick) return json(line(pick[1] ?? '', 'A-2', { status: pick[2] === 'pick' ? 'picked' : 'pending', picked_qty: pick[2] === 'pick' ? '2.000' : null }))
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function setOnline(value: boolean) {
  Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => value })
}

interface MountOptions { roles?: string[]; signedIn?: boolean; before?: () => void }

async function mountPage(component: unknown, path: string, options: MountOptions = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  if (options.signedIn !== false) session.me = { id: 'u1', username: 'ali', roles: options.roles ?? ['picker'], locale: 'uz', impersonator: null } as unknown as Me
  options.before?.()
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/staff/picking', component: empty },
      { path: '/staff/picking/:id', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof PickListPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => {
  localStorage.clear()
  setOnline(true)
})

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('picking domain', () => {
  it('puts my claimed orders first then oldest first', () => {
    const base = { number: 1, customer_first_name: null, item_count: 1, picked_count: 0, status: 'confirmed' }
    const sorted = sortQueue([
      { ...base, id: 'new', placed_at: '2026-11-19T10:00:00Z', picker: null },
      { ...base, id: 'old', placed_at: '2026-11-19T08:00:00Z', picker: null },
      { ...base, id: 'mine', placed_at: '2026-11-19T11:00:00Z', picker: { id: 'u1', name: 'ali' } }
    ], 'u1')
    expect(sorted.map((item) => item.id)).toEqual(['mine', 'old', 'new'])
  })

  it('groups server-sorted lines by zone', () => {
    expect(groupByZone(list().lines).map((group) => [group.zone, group.lines.map((l) => l.id)])).toEqual([['A', ['a', 'b']], ['B', ['c']]])
  })
})

describe('picking queue page', () => {
  it('lists orders, shows empty state, and claims into the pick list', async () => {
    stubApi((url) => {
      if (url === '/api/staff/picking/queue') return json({ items: [{ id: 'o1', number: 1042, placed_at: '2026-11-19T09:30:00Z', customer_first_name: 'Zara', item_count: 3, picked_count: 0, status: 'confirmed', picker: null }] })
      if (url === '/api/staff/picking/orders/o1/claim') return json(list())
      return undefined
    })
    const { wrapper, router } = await mountPage(PickQueuePage, '/staff/picking')
    expect(wrapper.findAll('[data-test="pick-queue-row"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('№ 1042')
    await wrapper.get('[data-test="pick-claim-o1"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking/o1')
  })

  it('shows the translated message when someone else claimed first', async () => {
    stubApi((url) => {
      if (url === '/api/staff/picking/queue') return json({ items: [{ id: 'o1', number: 1, placed_at: '2026-11-19T09:30:00Z', customer_first_name: null, item_count: 1, picked_count: 0, status: 'confirmed', picker: null }] })
      if (url.endsWith('/claim')) return fail('picking.already_claimed', 409)
      return undefined
    })
    const { wrapper, router } = await mountPage(PickQueuePage, '/staff/picking')
    await wrapper.get('[data-test="pick-claim-o1"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="pick-queue-error"]').text()).toBe('Bu buyurtmani boshqa yigʻuvchi oldi.')
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking')
  })

  it('shows the empty state', async () => {
    stubApi((url) => (url === '/api/staff/picking/queue' ? json({ items: [] }) : undefined))
    const { wrapper } = await mountPage(PickQueuePage, '/staff/picking')
    expect(wrapper.find('[data-test="pick-queue-empty"]').exists()).toBe(true)
  })
})

describe('pick list page', () => {
  it('renders header, zones, weighed label, policy hint and disabled placeholders', async () => {
    stubApi()
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    expect(wrapper.get('[data-test="pick-title"]').text()).toBe('Buyurtma № 1042')
    expect(wrapper.get('[data-test="pick-customer"]').text()).toBe('Zara · 14:30')
    expect(wrapper.get('[data-test="pick-progress"]').text()).toBe('0 / 3')
    expect(wrapper.findAll('[data-test="pick-zone"]')).toHaveLength(2)
    expect(wrapper.findAll('[data-test="pick-qty"]')[1]?.text()).toBe('2 kg · tortiladi')
    expect(wrapper.get('[data-test="pick-policy"]').text()).toContain('soʻrang')
    expect(wrapper.get('[data-test="pick-not-found"]').attributes('disabled')).toBeDefined()
    const done = wrapper.get('[data-test="pick-done"]')
    expect(done.text()).toBe('Yigʻildi · yana 3 ta qoldi')
    expect(done.attributes('disabled')).toBeDefined()
  })

  it('tap marks a line picked and a second tap unpicks, in order', async () => {
    stubApi()
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    await wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="pick-line"]')[0]?.attributes('data-status')).toBe('picked')
    expect(wrapper.get('[data-test="pick-progress"]').text()).toBe('1 / 3')
    await wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    await flushPromises()
    expect(calls).toEqual(['/api/staff/picking/orders/o1/items/a/pick', '/api/staff/picking/orders/o1/items/a/unpick'])
    expect(wrapper.findAll('[data-test="pick-line"]')[0]?.attributes('data-status')).toBe('pending')
  })

  it('a scan from the keyboard wedge picks the matching line through the scan endpoint', async () => {
    stubApi((url) => (url.endsWith('/scan') ? json(line('c', 'B-1', { status: 'picked', picked_qty: '2.000' })) : undefined))
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    for (const key of [...'bc-c', 'Enter']) window.dispatchEvent(new KeyboardEvent('keydown', { key }))
    await flushPromises()
    expect(calls).toEqual(['/api/staff/picking/orders/o1/scan'])
    expect(wrapper.findAll('[data-test="pick-line"]')[2]?.attributes('data-status')).toBe('picked')
  })

  it('a conflict rolls the line back and shows the translated message', async () => {
    stubApi((url) => (url.endsWith('/pick') ? fail('picking.not_claimer', 403) : undefined))
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    await wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="pick-line"]')[0]?.attributes('data-status')).toBe('pending')
    expect(wrapper.get('[data-test="pick-error"]').text()).toBe('Bu buyurtmani boshqa yigʻuvchi yigʻyapti.')
    expect(wrapper.find('[data-test="pick-pending"]').exists()).toBe(false)
  })

  it('offline actions persist, survive reload and replay in order when back online', async () => {
    stubApi()
    setOnline(false)
    const first = await mountPage(PickListPage, '/staff/picking/o1')
    await first.wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    await first.wrapper.findAll('[data-test="pick-check"]')[2]?.trigger('click')
    await flushPromises()
    expect(calls).toEqual([])
    expect(first.wrapper.get('[data-test="pick-pending"]').text()).toBe('2 ta amal yuborilmagan')
    expect(first.wrapper.find('[data-test="pick-offline"]').exists()).toBe(true)
    expect(JSON.parse(localStorage.getItem(queueKey('u1', 'o1')) ?? '[]')).toHaveLength(2)
    mounted.splice(0).forEach((wrapper) => wrapper.unmount())

    const second = await mountPage(PickListPage, '/staff/picking/o1')
    expect(second.wrapper.findAll('[data-test="pick-line"]')[0]?.attributes('data-status')).toBe('picked')
    expect(second.wrapper.get('[data-test="pick-pending"]').text()).toBe('2 ta amal yuborilmagan')
    setOnline(true)
    window.dispatchEvent(new Event('online'))
    await flushPromises()
    expect(calls).toEqual(['/api/staff/picking/orders/o1/items/a/pick', '/api/staff/picking/orders/o1/items/c/pick'])
    expect(second.wrapper.find('[data-test="pick-pending"]').exists()).toBe(false)
    expect(localStorage.getItem(queueKey('u1', 'o1'))).toBe('[]')
  })

  it('retries a network failure with backoff and keeps order', async () => {
    vi.useFakeTimers()
    let down = true
    stubApi((url) => {
      if (down && url.includes('/items/')) throw new TypeError('network')
      return undefined
    })
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    await wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    await wrapper.findAll('[data-test="pick-check"]')[2]?.trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="pick-pending"]').text()).toBe('2 ta amal yuborilmagan')
    down = false
    calls.length = 0
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()
    expect(calls).toEqual(['/api/staff/picking/orders/o1/items/a/pick', '/api/staff/picking/orders/o1/items/c/pick'])
    expect(wrapper.find('[data-test="pick-pending"]').exists()).toBe(false)
  })

  it('sign-out resets the pick list state', async () => {
    stubApi()
    await mountPage(PickListPage, '/staff/picking/o1')
    const store = usePickListStore()
    expect(store.list).not.toBeNull()
    store.resetForSession()
    expect(store.list).toBeNull()
    expect(store.pendingCount).toBe(0)
  })
})

const uuidV4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

describe('picking review fixes', () => {
  it('falls back to a random v4 uuid from getRandomValues and to a counter only without crypto', () => {
    const viaBytes = { getRandomValues: <T extends ArrayBufferView | null>(array: T) => globalThis.crypto.getRandomValues(array as unknown as Uint8Array<ArrayBuffer>) as unknown as T }
    const first = newActionId(viaBytes)
    const second = newActionId(viaBytes)
    expect(first).toMatch(uuidV4)
    expect(second).toMatch(uuidV4)
    expect(first).not.toBe(second)
    const a = newActionId(undefined)
    const b = newActionId(undefined)
    expect(a).toMatch(uuidV4)
    expect(a).not.toBe(b)
  })

  it('pick then unpick that both conflict ends matching the server list', async () => {
    let gets = 0
    stubApi((url) => {
      if (url === '/api/staff/picking/orders/o1') {
        gets += 1
        const body = list()
        if (gets > 1) body.lines[1] = line('b', 'A-10', { status: 'picked', picked_qty: '2.000' })
        return json(body)
      }
      if (/\/items\/a\/(pick|unpick)$/.test(url)) return fail('picking.not_open', 409)
      return undefined
    })
    setOnline(false)
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    await wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    await wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    setOnline(true)
    window.dispatchEvent(new Event('online'))
    await flushPromises()
    const statuses = wrapper.findAll('[data-test="pick-line"]').map((row) => row.attributes('data-status'))
    expect(statuses).toEqual(['pending', 'picked', 'pending'])
    expect(wrapper.get('[data-test="pick-progress"]').text()).toBe('1 / 3')
    expect(wrapper.find('[data-test="pick-pending"]').exists()).toBe(false)
    expect(gets).toBe(3)
  })

  it('reload while offline shows the stored list with the queue applied and syncs later', async () => {
    let down = false
    stubApi(() => {
      if (down) throw new TypeError('network')
      return undefined
    })
    const first = await mountPage(PickListPage, '/staff/picking/o1')
    down = true
    setOnline(false)
    await first.wrapper.findAll('[data-test="pick-check"]')[2]?.trigger('click')
    await flushPromises()
    expect(localStorage.getItem(listKey('u1', 'o1'))).not.toBeNull()
    mounted.splice(0).forEach((wrapper) => wrapper.unmount())

    const second = await mountPage(PickListPage, '/staff/picking/o1')
    expect(second.wrapper.find('[data-test="pick-load-error"]').exists()).toBe(false)
    expect(second.wrapper.findAll('[data-test="pick-line"]')[2]?.attributes('data-status')).toBe('picked')
    expect(second.wrapper.get('[data-test="pick-pending"]').text()).toBe('1 ta amal yuborilmagan')
    down = false
    setOnline(true)
    window.dispatchEvent(new Event('online'))
    await flushPromises()
    expect(calls).toEqual(['/api/staff/picking/orders/o1/items/c/pick'])
    expect(second.wrapper.find('[data-test="pick-pending"]').exists()).toBe(false)
  })

  it('flushes a stored queue by order id even when the list cannot be loaded', async () => {
    localStorage.setItem(queueKey('u1', 'o1'), JSON.stringify([{ id: 'x1', kind: 'pick', itemId: 'a', code: null }]))
    stubApi((url) => (url === '/api/staff/picking/orders/o1' ? fail('internal', 500) : undefined))
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    expect(wrapper.find('[data-test="pick-load-error"]').exists()).toBe(true)
    expect(calls).toEqual(['/api/staff/picking/orders/o1/items/a/pick'])
    expect(localStorage.getItem(queueKey('u1', 'o1'))).toBe('[]')
  })

  it('opening a list adopted from claim still refetches it from the server', async () => {
    stubApi((url) => {
      if (url !== '/api/staff/picking/orders/o1') return undefined
      const body = list()
      body.lines[2] = line('c', 'B-1', { status: 'picked', picked_qty: '2.000' })
      return json(body)
    })
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1', { before: () => usePickListStore().adopt(list() as never) })
    expect(wrapper.findAll('[data-test="pick-line"]')[2]?.attributes('data-status')).toBe('picked')
  })

  it('waits for the session before opening and never stores an anonymous key', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1', { signedIn: false })
    expect(fetchFn).not.toHaveBeenCalled()
    expect(Object.keys(localStorage).some((key) => key.includes('anon'))).toBe(false)
    useSessionStore().me = { id: 'u1', username: 'ali', roles: ['picker'], locale: 'uz', impersonator: null } as unknown as Me
    await flushPromises()
    expect(wrapper.get('[data-test="pick-title"]').text()).toBe('Buyurtma № 1042')
  })

  it.each([
    [['picker'], true],
    [['operator'], false]
  ])('check buttons for roles %j on an order claimed by someone else are disabled=%s', async (roles, disabled) => {
    stubApi((url) => (url === '/api/staff/picking/orders/o1' ? json({ ...list(), picker: { id: 'u2', name: null } }) : undefined))
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1', { roles })
    expect(wrapper.findAll('[data-test="pick-check"]')[0]?.attributes('disabled') !== undefined).toBe(disabled)
  })

  it('shows the translated stock_negative message and has the key in every catalogue', async () => {
    stubApi((url) => (url.endsWith('/pick') ? fail('picking.stock_negative', 422) : undefined))
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    await wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="pick-error"]').text()).toBe('Bu mahsulot qoldigʻi noldan pastga tushadi. Operatorga ayting.')
    for (const locale of ['uz', 'ru', 'en'] as const) {
      const errors = (messages[locale] as unknown as { errors: { picking: Record<string, string> } }).errors.picking
      expect(errors.stock_negative).toBeTruthy()
      expect(errors.order_not_found).toBeTruthy()
    }
  })

  it('follows the artboard: green picked row, labelled progressbar, hidden done hint', async () => {
    stubApi()
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    await wrapper.findAll('[data-test="pick-check"]')[0]?.trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="pick-line"]')[0]?.classes()).toContain('pick__row--done')
    const bar = wrapper.get('[data-test="pick-bar"]')
    expect(bar.attributes('role')).toBe('progressbar')
    expect(bar.attributes('aria-valuenow')).toBe('1')
    expect(bar.attributes('aria-valuemax')).toBe('3')
    expect(bar.attributes('aria-label')).toBe('Yigʻilgan qatorlar')
    const hint = wrapper.get('[data-test="pick-done-hint"]')
    expect(hint.classes()).toContain('pick__sr')
    expect(wrapper.get('[data-test="pick-done"]').attributes('aria-describedby')).toBe(hint.attributes('id'))
  })

  it('keeps the camera scanner available when the list fails to load', async () => {
    stubApi((url) => (url === '/api/staff/picking/orders/o1' ? fail('internal', 500) : undefined))
    const { wrapper } = await mountPage(PickListPage, '/staff/picking/o1')
    expect(wrapper.find('[data-test="pick-load-error"]').exists()).toBe(true)
    await wrapper.get('[data-test="pick-scan"]').trigger('click')
    expect(wrapper.find('[data-test="pick-camera"]').exists()).toBe(true)
  })

  it('queue refreshes minutes and polls every 30 s, and stops after unmount', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    vi.setSystemTime(new Date('2026-11-19T09:31:00Z'))
    let queueCalls = 0
    stubApi((url) => {
      if (url !== '/api/staff/picking/queue') return undefined
      queueCalls += 1
      return json({ items: [{ id: 'o1', number: 1, placed_at: '2026-11-19T09:30:00Z', customer_first_name: null, item_count: 1, picked_count: 0, status: 'confirmed', picker: { id: 'u2', name: null } }] })
    })
    const { wrapper } = await mountPage(PickQueuePage, '/staff/picking')
    expect(wrapper.text()).toContain('1 daqiqa oldin')
    expect(wrapper.text()).toContain('Boshqa yigʻuvchi oldi')
    vi.setSystemTime(new Date('2026-11-19T09:35:00Z'))
    await vi.advanceTimersByTimeAsync(30000)
    await flushPromises()
    expect(queueCalls).toBe(2)
    expect(wrapper.text()).toContain('5 daqiqa oldin')
    expect(usePickQueueStore().state).toBe('ready')
    mounted.splice(0).forEach((item) => item.unmount())
    await vi.advanceTimersByTimeAsync(60000)
    expect(queueCalls).toBe(2)
  })

  it.each([
    [['picker'], true],
    [['cashier'], false]
  ])('staff toolbar shows the picking link for roles %j: %s', async (roles, shown) => {
    stubApi()
    const passthrough = { template: '<div><slot /></div>' }
    const pinia = createPinia()
    setActivePinia(pinia)
    const session = useSessionStore()
    session.status = 'signed_in'
    session.me = { id: 'u1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: passthrough }] })
    await router.push('/staff')
    const wrapper = mount(StaffLayout, {
      global: {
        plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]],
        stubs: { 'q-icon': true, 'q-spinner': true, 'q-layout': passthrough, 'q-header': passthrough, 'q-toolbar': passthrough, 'q-toolbar-title': passthrough, 'q-page-container': passthrough, 'router-view': true }
      }
    })
    mounted.push(wrapper)
    expect(wrapper.find('[data-test="nav-picking"]').exists()).toBe(shown)
    if (shown) expect(wrapper.get('[data-test="nav-picking"]').text()).toContain('Yigʻish')
  })
})
