// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import OperationsPage from '../src/ui/staff/operations/OperationsPage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { boardStatuses, type Board, type BoardCard, type BoardStatus } from '../src/core/api/operations'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number, fields: Record<string, unknown> | null = null) => json({ code, message: code, fields }, status)

const card = (overrides: Partial<BoardCard> = {}): BoardCard => ({
  id: 'o3', number: 1044, status: 'packed', placed_at: '2026-11-19T05:00:00Z', status_since: '2026-11-19T05:07:00Z', age_minutes: 12, status_minutes: 5,
  customer: { first_name: 'Zara', phone: null }, landmark: null, total: 50000, payment_method: 'transfer', amount_due: 0,
  payment_status: 'paid', picker: null, courier: null, pending_requests: 0, flags: [], delivery_provider: null, delivery_status: null, tracking_url: null, ...overrides
})

function board(cards: BoardCard[], version = 'v1'): Board {
  return {
    version, generated_at: '2026-11-19T05:12:00Z', thresholds: { late_minutes: 45, stuck_minutes: 20 }, summary: { delivered_today: 0, cancelled_today: 0 },
    columns: boardStatuses.map((status: BoardStatus) => {
      const items = cards.filter((item) => item.status === status)
      return { status, count: items.length, cards: items }
    })
  }
}

const orderDetail = {
  id: 'o3', number: 1044, status: 'packed', placed_at: '2026-11-19T05:30:00Z', source: 'catalog', customer: { id: 'c1', name: 'Zara', phone: null },
  substitution_policy: 'call_me', payment_method: 'transfer', payment_status: 'paid',
  address: { lat: null, lng: null, landmark: 'Bazaar', street: null, house: null, phone: null, label: null },
  delivery_zone_id: null, delivery_zone_name: null, subtotal: 50000, delivery_fee: 0, total: 50000, note: null, items: [],
  events: [], allowed_events: [], payments: [], delivery: null, amount_paid: 50000, amount_due: 0
}

type Handler = (url: string, init?: RequestInit) => Response | undefined
const calls: { url: string; method: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []

function stubApi(handler: Handler) {
  calls.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith('/delivery/yandex/estimate')) return fail('delivery.yandex_api_unavailable', 409)
    calls.push({ url, method: init?.method ?? 'GET', body: init?.body ? JSON.parse(String(init.body)) : null })
    return handler(url, init) ?? fail('internal', 500)
  }))
}

async function mountPage() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles: ['operator'], locale: 'uz', impersonator: null } as unknown as Me
  const empty = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/admin/orders', name: 'admin-orders', component: empty }, { path: '/staff/picking/:id/slip', name: 'staff-pick-slip', component: empty }, { path: '/:p(.*)*', component: empty }] })
  await router.push('/staff/operations')
  const wrapper = mount(OperationsPage, {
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

const boardGets = () => calls.filter((call) => call.url.endsWith('/staff/operations/board')).length

describe('Yandex on the operations board', () => {
  it('shows the Yandex action on packed and delivery_failed cards only', async () => {
    stubApi((url) => (url.endsWith('/board') ? json(board([card(), card({ id: 'o4', number: 1045, status: 'delivery_failed' }), card({ id: 'o5', number: 1046, status: 'confirmed' })])) : undefined))
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="card-o3"] [data-test="card-yandex-open"]').text()).toContain('Yandex')
    expect(wrapper.find('[data-test="card-o4"] [data-test="card-yandex-open"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="card-o5"] [data-test="card-yandex-open"]').exists()).toBe(false)
  })

  it('loads the order, assigns Yandex and refreshes the board', async () => {
    let assigned = false
    stubApi((url, init) => {
      if (url.endsWith('/board')) return json(board([assigned ? card({ delivery_provider: 'yandex', delivery_status: 'assigned', tracking_url: 'https://go.yandex/route/abc' }) : card()], assigned ? 'v2' : 'v1'))
      if (url.endsWith('/admin/orders/o3/delivery/yandex') && init?.method === 'POST') {
        assigned = true
        return json(orderDetail)
      }
      if (url.endsWith('/admin/orders/o3')) return json(orderDetail)
      return undefined
    })
    const wrapper = await mountPage()
    const before = boardGets()
    await wrapper.find('[data-test="card-o3"] [data-test="card-yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="card-o3"] [data-test="yandex-dialog"]').exists()).toBe(true)
    await wrapper.find('[data-test="yandex-url"]').setValue('https://go.yandex/route/abc')
    await wrapper.find('[data-test="yandex-submit"]').trigger('click')
    await flushPromises()
    const post = calls.find((call) => call.method === 'POST')
    expect(post?.url).toContain('/admin/orders/o3/delivery/yandex')
    expect(post?.body).toMatchObject({ tracking_url: 'https://go.yandex/route/abc' })
    expect(boardGets()).toBeGreaterThan(before)
    expect(wrapper.find('[data-test="card-o3"] [data-test="yandex-dialog"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="card-o3"] [data-test="card-yandex-badge"]').exists()).toBe(true)
  })

  it('keeps the dialog open with the prepayment error and does not refresh after a failed assign', async () => {
    stubApi((url, init) => {
      if (url.endsWith('/board')) return json(board([card({ payment_method: 'cash', amount_due: 50000, payment_status: 'unpaid' })]))
      if (url.endsWith('/delivery/yandex') && init?.method === 'POST') return fail('delivery.prepayment_required', 409, { amount_due: 50000 })
      if (url.endsWith('/admin/orders/o3')) return json({ ...orderDetail, amount_due: 50000, amount_paid: 0 })
      return undefined
    })
    const wrapper = await mountPage()
    await wrapper.find('[data-test="card-yandex-open"]').trigger('click')
    await flushPromises()
    const before = boardGets()
    await wrapper.find('[data-test="yandex-url"]').setValue('https://go.yandex/route/abc')
    await wrapper.find('[data-test="yandex-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="yandex-prepayment"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="yandex-dialog"]').exists()).toBe(true)
    expect(boardGets()).toBe(before)
  })

  it('shows a load error when the order cannot be loaded and cancel closes the panel', async () => {
    stubApi((url) => (url.endsWith('/board') ? json(board([card()])) : undefined))
    const wrapper = await mountPage()
    await wrapper.find('[data-test="card-yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="card-yandex-load-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="yandex-dialog"]').exists()).toBe(false)
    await wrapper.find('[data-test="card-yandex-load-error"] button').trigger('click')
    expect(wrapper.find('[data-test="card-yandex-panel"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="card-yandex-open"]').exists()).toBe(true)
  })

  it('closes the card Yandex panel and hides its action while the order drawer is open', async () => {
    stubApi((url) => {
      if (url.endsWith('/board')) return json(board([card(), card({ id: 'o4', number: 1045, status: 'delivery_failed' })]))
      if (url.endsWith('/admin/orders/o3')) return json(orderDetail)
      if (url.endsWith('/admin/orders/o4')) return json({ ...orderDetail, id: 'o4', number: 1045, status: 'delivery_failed' })
      return undefined
    })
    const wrapper = await mountPage()
    await wrapper.find('[data-test="card-o3"] [data-test="card-yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="card-o3"] [data-test="yandex-dialog"]').exists()).toBe(true)
    await wrapper.find('[data-test="card-o4"] [data-test="card-details"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="ops-drawer"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="card-yandex-panel"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="card-yandex-open"]').exists()).toBe(false)
    await wrapper.find('[data-test="ops-drawer-close"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="card-yandex-panel"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="card-o3"] [data-test="card-yandex-open"]').exists()).toBe(true)
  })

  it('uses the update label on submit when the card already has Yandex', async () => {
    stubApi((url) => {
      if (url.endsWith('/board')) return json(board([card({ status: 'delivery_failed', delivery_provider: 'yandex', delivery_status: 'failed', tracking_url: 'https://go.yandex/route/abc' }), card({ id: 'o4', number: 1045 })]))
      if (url.endsWith('/admin/orders/o3')) return json({ ...orderDetail, status: 'delivery_failed' })
      if (url.endsWith('/admin/orders/o4')) return json({ ...orderDetail, id: 'o4', number: 1045 })
      return undefined
    })
    const wrapper = await mountPage()
    await wrapper.find('[data-test="card-o3"] [data-test="card-yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="card-o3"] [data-test="yandex-submit"]').text()).toContain('Havolani yangilash')
    await wrapper.find('[data-test="card-o3"] [data-test="yandex-cancel"]').trigger('click')
    await wrapper.find('[data-test="card-o4"] [data-test="card-yandex-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="card-o4"] [data-test="yandex-submit"]').text()).toContain('Yandexga biriktirish')
  })

  it('shows a Yandex badge with a tracking link that opens in a new tab', async () => {
    stubApi((url) => (url.endsWith('/board') ? json(board([card({ status: 'out_for_delivery', delivery_provider: 'yandex', delivery_status: 'picked_up', tracking_url: 'https://go.yandex/route/abc' }), card({ id: 'o6', number: 1047, status: 'out_for_delivery', delivery_provider: 'own' })])) : undefined))
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="card-o3"] [data-test="card-yandex-badge"]').text()).toContain('Yandex')
    const link = wrapper.find('[data-test="card-o3"] [data-test="card-yandex-link"]')
    expect(link.attributes('href')).toBe('https://go.yandex/route/abc')
    expect(link.attributes('target')).toBe('_blank')
    expect(link.attributes('rel')).toContain('noopener')
    expect(wrapper.find('[data-test="card-o6"] [data-test="card-yandex"]').exists()).toBe(false)
  })
})
