// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import PickListPage from '../src/ui/staff/picking/PickListPage.vue'
import { messages } from '../src/core/i18n'
import uz from '../src/core/i18n/uz'
import ru from '../src/core/i18n/ru'
import en from '../src/core/i18n/en'
import { useSessionStore } from '../src/core/stores/session'
import { usePickListStore } from '../src/core/stores/picking'
import { nothingToPack } from '../src/core/domain/packing'
import { ApiError } from '../src/core/api/errors'
import type { Me } from '../src/core/api/types'
import type { PickingApi, PickLine } from '../src/core/api/picking'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

function line(overrides: Partial<PickLine> = {}): PickLine {
  return { id: 'm', product_id: 'p-m', name_uz: 'Sut', name_ru: 'Молоко', unit: 'piece', step: '1', is_weighed: false, requested_qty: '1.000', picked_qty: null, status: 'out', shelf_location: 'B-1', zone: 'B', barcodes: [], unit_price: 9000, line_total: 9000, weight_approval: null, request: null, ...overrides }
}
function list(lines: PickLine[] = [line()], overrides: Record<string, unknown> = {}) {
  return { id: 'o1', number: 7, status: 'picking', customer_first_name: 'Zara', placed_at: '2026-11-19T09:30:00Z', substitution_policy: 'call_me', note: null, customer_phone: '+998 90 123 45 67', landmark: null, payment_method: 'cash', picker: { id: 'u1', name: 'ali' }, progress: { done: 0, total: lines.length }, lines, ...overrides }
}

const closeUrl = '/api/staff/picking/orders/o1/close-empty'
const posts: string[] = []
const mounted: { unmount: () => void }[] = []
function stub(payload: ReturnType<typeof list>, close: () => Response | Promise<Response> = () => json({ order_status: 'cancelled' })) {
  posts.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') posts.push(url)
    if (url === '/api/staff/picking/orders/o1') return json(payload)
    if (url === closeUrl) return close()
    return fail('internal', 500)
  }))
}

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' }, OrderChatButton: { template: '<button data-test="staff-chat-open" />' } }

async function mountPage(roles: string[] = ['picker'], userId = 'u1') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: userId, username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/staff/picking/:id', component: { template: '<div />' } }, { path: '/:rest(.*)*', component: { template: '<div />' } }] })
  await router.push('/staff/picking/o1')
  const wrapper = mount(PickListPage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => {
  localStorage.clear()
  Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => true })
})
afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('nothingToPack', () => {
  it.each([
    ['one line out', [line()], 0, 'picking', true],
    ['out and substituted originals only', [line(), line({ id: 'b', status: 'substituted' })], 0, 'picking', true],
    ['a picked line', [line(), line({ id: 'b', status: 'picked' })], 0, 'picking', false],
    ['a pending line', [line(), line({ id: 'b', status: 'pending' })], 0, 'picking', false],
    ['an open request on a line', [line({ request: { id: 'r', kind: 'substitute', proposed_qty: '1', proposed_line_total: 0 } })], 0, 'picking', false],
    ['a pending weight approval', [line({ weight_approval: 'pending' })], 0, 'picking', false],
    ['offline actions still queued', [line()], 1, 'picking', false],
    ['awaiting customer', [line()], 0, 'awaiting_customer', false],
    ['not yet started', [line()], 0, 'confirmed', false],
    ['already cancelled', [line()], 0, 'cancelled', false],
    ['no status', [line()], 0, undefined, false],
    ['no lines', [], 0, 'picking', false]
  ] as const)('%s', (_name, lines, pending, status, expected) => {
    expect(nothingToPack(lines, pending, status)).toBe(expected)
  })
})

describe('close-empty texts', () => {
  it('exist in uz, ru and en', () => {
    expect(uz.picking.closeEmpty).toEqual({ notice: 'Bu buyurtmada beriladigan mahsulot qolmadi.', hint: 'Mijozga xabar bering, soʻng buyurtmani yoping.', button: 'Buyurtmani yopish', ask: 'Buyurtma bekor qilinadi va mijozga xabar boradi. Yopilsinmi?', yes: 'Ha, yopish', no: 'Yoʻq', done: 'Buyurtma yopildi' })
    expect(ru.picking.closeEmpty.notice).toBe('В этом заказе не осталось товаров.')
    expect(ru.picking.closeEmpty.hint).toBe('Сообщите клиенту и закройте заказ.')
    expect(ru.picking.closeEmpty.button).toBe('Закрыть заказ')
    expect(en.picking.closeEmpty.button).toBe('Close order')
    expect(uz.errors.picking.not_empty).toBe('Bu buyurtmada qadoqlanadigan mahsulot bor.')
    expect(Object.keys(ru.picking.closeEmpty)).toEqual(Object.keys(uz.picking.closeEmpty))
    expect(Object.keys(en.picking.closeEmpty)).toEqual(Object.keys(uz.picking.closeEmpty))
    expect(ru.errors.picking.not_empty).toBeTruthy()
    expect(en.errors.picking.not_empty).toBeTruthy()
  })
})

describe('pick list store closeEmpty', () => {
  function client(closeEmpty: PickingApi['closeEmpty']): PickingApi {
    return { get: vi.fn(async () => list()), closeEmpty } as unknown as PickingApi
  }
  it('marks the order cancelled and ignores a second call while pending', async () => {
    setActivePinia(createPinia())
    const store = usePickListStore()
    let release: (value: { order_status: string }) => void = () => undefined
    const closeEmpty = vi.fn(() => new Promise<{ order_status: string }>((resolve) => (release = resolve)))
    const api = client(closeEmpty)
    await store.open('o1', 'u1', api)
    const first = store.closeEmpty(api)
    expect(store.closing).toBe(true)
    expect(await store.closeEmpty(api)).toBe(false)
    release({ order_status: 'cancelled' })
    expect(await first).toBe(true)
    expect(closeEmpty).toHaveBeenCalledTimes(1)
    expect(store.closing).toBe(false)
    expect(store.list?.status).toBe('cancelled')
  })
  it('keeps the order and stores the error code when the server refuses', async () => {
    setActivePinia(createPinia())
    const store = usePickListStore()
    const api = client(vi.fn(async () => {
      throw new ApiError('picking.not_empty', 409)
    }))
    await store.open('o1', 'u1', api)
    expect(await store.closeEmpty(api)).toBe(false)
    expect(store.closeError).toBe('picking.not_empty')
    expect(store.closing).toBe(false)
    expect(store.list?.status).toBe('picking')
  })
  it('drops a late answer after the session was reset', async () => {
    setActivePinia(createPinia())
    const store = usePickListStore()
    let release: (value: { order_status: string }) => void = () => undefined
    const api = client(vi.fn(() => new Promise<{ order_status: string }>((resolve) => (release = resolve))))
    await store.open('o1', 'u1', api)
    const pending = store.closeEmpty(api)
    store.resetForSession()
    release({ order_status: 'cancelled' })
    expect(await pending).toBe(false)
    expect(store.list).toBeNull()
    expect(store.closing).toBe(false)
  })
})

describe('pick list page with nothing left to pack', () => {
  it('shows the notice and the close button instead of the pack button', async () => {
    stub(list())
    const { wrapper } = await mountPage()
    const notice = wrapper.get('[data-test="pick-nothing-left"]')
    expect(notice.text()).toContain('Bu buyurtmada beriladigan mahsulot qolmadi.')
    expect(notice.text()).toContain('Mijozga xabar bering, soʻng buyurtmani yoping.')
    expect(wrapper.get('[data-test="pick-close-empty"]').text()).toContain('Buyurtmani yopish')
    expect(wrapper.find('[data-test="pick-done"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-call"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="staff-chat-open"]').exists()).toBe(true)
    expect(posts).toEqual([])
  })

  it('confirm closes the order once, shows the done state and returns to the staff orders screen', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let release: (value: Response) => void = () => undefined
    stub(list(), () => new Promise<Response>((resolve) => (release = resolve)))
    const { wrapper, router } = await mountPage()
    await wrapper.get('[data-test="pick-close-empty"]').trigger('click')
    expect(wrapper.get('[data-test="pick-close-confirm"]').text()).toContain('Buyurtma bekor qilinadi va mijozga xabar boradi. Yopilsinmi?')
    expect(wrapper.get('[data-test="pick-close-yes"]').text()).toContain('Ha, yopish')
    expect(posts).toEqual([])
    await wrapper.get('[data-test="pick-close-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="pick-close-yes"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="pick-close-no"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="pick-close-yes"]').trigger('click')
    release(json({ order_status: 'cancelled' }))
    await flushPromises()
    expect(posts).toEqual([closeUrl])
    expect(wrapper.get('[data-test="pick-close-done"]').text()).toContain('Buyurtma yopildi')
    expect(wrapper.find('[data-test="pick-close-empty"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-done"]').exists()).toBe(false)
    expect(router.currentRoute.value.path).toBe('/staff/picking/o1')
    vi.advanceTimersByTime(1200)
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/staff/picking')
  })

  it('does not leave after the page was unmounted during the done state', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    stub(list())
    const { wrapper, router } = await mountPage()
    await wrapper.get('[data-test="pick-close-empty"]').trigger('click')
    await wrapper.get('[data-test="pick-close-yes"]').trigger('click')
    await flushPromises()
    const replace = vi.spyOn(router, 'replace')
    mounted.splice(0).forEach((item) => item.unmount())
    vi.advanceTimersByTime(5000)
    await flushPromises()
    expect(replace).not.toHaveBeenCalled()
  })

  it('Yoʻq cancels without calling the server', async () => {
    stub(list())
    const { wrapper, router } = await mountPage()
    await wrapper.get('[data-test="pick-close-empty"]').trigger('click')
    expect(wrapper.get('[data-test="pick-close-no"]').text()).toContain('Yoʻq')
    await wrapper.get('[data-test="pick-close-no"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([])
    expect(wrapper.find('[data-test="pick-close-confirm"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-close-empty"]').exists()).toBe(true)
    expect(router.currentRoute.value.path).toBe('/staff/picking/o1')
  })

  it('a server error keeps the page and shows the text', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    stub(list(), () => fail('picking.not_empty', 409))
    const { wrapper, router } = await mountPage()
    await wrapper.get('[data-test="pick-close-empty"]').trigger('click')
    await wrapper.get('[data-test="pick-close-yes"]').trigger('click')
    await flushPromises()
    expect(posts).toEqual([closeUrl])
    expect(wrapper.get('[data-test="pick-close-error"]').text()).toBe('Bu buyurtmada qadoqlanadigan mahsulot bor.')
    expect(wrapper.find('[data-test="pick-close-done"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pick-close-empty"]').attributes('disabled')).toBeUndefined()
    vi.advanceTimersByTime(5000)
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/staff/picking/o1')
  })

  it.each([
    ['the order awaits the customer', list([line()], { status: 'awaiting_customer' })],
    ['a substitute question is open', list([line({ status: 'pending', request: { id: 'r', kind: 'substitute', proposed_qty: '1', proposed_line_total: 0 } })], { status: 'awaiting_customer' })],
    ['a line is picked', list([line(), line({ id: 'b', product_id: 'p-b', status: 'picked', picked_qty: '1.000' })])],
    ['a line is still pending', list([line(), line({ id: 'b', product_id: 'p-b', status: 'pending' })])]
  ])('is not shown when %s', async (_name, payload) => {
    stub(payload)
    const { wrapper } = await mountPage()
    expect(wrapper.find('[data-test="pick-nothing-left"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-close-empty"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-done"]').exists()).toBe(true)
  })

  it('is not shown to a picker who does not hold the order', async () => {
    stub(list())
    const { wrapper } = await mountPage(['picker'], 'u2')
    expect(wrapper.find('[data-test="pick-close-empty"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-nothing-left"]').exists()).toBe(false)
  })
})
