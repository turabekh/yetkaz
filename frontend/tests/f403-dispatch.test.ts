// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import CourierPage from '../src/ui/staff/courier/CourierPage.vue'
import OrderDelivery from '../src/ui/admin/orders/OrderDelivery.vue'
import OperationsCard from '../src/ui/staff/operations/OperationsCard.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { useCourierStore } from '../src/core/stores/courier'
import { useAdminOrderStore } from '../src/core/stores/adminOrders'
import type { CourierApi, Delivery } from '../src/core/api/courier'
import type { BoardCard } from '../src/core/api/operations'
import type { AdminOrderDetail } from '../src/core/api/adminOrders'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

function delivery(overrides: Partial<Delivery> = {}): Delivery {
  return {
    id: 'd1', order_id: 'o1', order_number: 1042, order_status: 'packed', provider: 'own', status: 'assigned',
    courier: { id: 'u1', name: 'Sam', phone: null }, customer_first_name: 'Zara', customer_phone: null,
    address: { lat: null, lng: null, landmark: null, street: null, house: null, phone: null },
    bag_count: 1, payment_method: 'cash', payment_status: 'unpaid', total: 68000, amount_to_collect: 68000, cash_expected: 68000,
    cash_collected: null, problem: null, assigned_at: null, picked_up_at: null, delivered_at: null, failed_at: null, ...overrides
  }
}

const card = (overrides: Partial<BoardCard> = {}): BoardCard => ({
  id: 'o1', number: 1042, status: 'packed', placed_at: '2026-11-19T05:00:00Z', status_since: '2026-11-19T05:07:00Z', age_minutes: 12, status_minutes: 5,
  customer: { first_name: 'Zara', phone: null }, landmark: null, total: 68000, payment_method: 'cash', amount_due: 68000,
  payment_status: 'unpaid', picker: null, courier: null, pending_requests: 0, flags: [], ...overrides
})

const posts: { url: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []

function stubApi(handler: (url: string, init?: RequestInit) => Response | Promise<Response> | undefined) {
  posts.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') posts.push({ url, body: init.body ? JSON.parse(String(init.body)) : null })
    return (await handler(url, init)) ?? fail('internal', 500)
  }))
}

function setup(roles: string[]) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'sam', roles, locale: 'uz', impersonator: null } as unknown as Me
  return pinia
}

async function mountWith(component: unknown, pinia: ReturnType<typeof createPinia>, props: Record<string, unknown> = {}) {
  const empty = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: empty }] })
  await router.push('/')
  const wrapper = mount(component as typeof CourierPage, {
    props,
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

describe('courier shift toggle', () => {
  it('shows the server shift state and turns the shift on', async () => {
    stubApi((url) => {
      if (url === '/api/staff/courier/deliveries') return json({ items: [], cash_total: 0, on_shift: false })
      if (url === '/api/staff/courier/shift') return json({ on_shift: true })
      return undefined
    })
    const wrapper = await mountWith(CourierPage, setup(['courier']))
    expect(wrapper.find('[data-test="shift-state"]').text()).toBe('Dam olyapman')
    const toggle = wrapper.find('[data-test="shift-toggle"]')
    expect((toggle.element as HTMLInputElement).checked).toBe(false)
    ;(toggle.element as HTMLInputElement).checked = true
    await toggle.trigger('change')
    await flushPromises()
    expect(posts).toEqual([{ url: '/api/staff/courier/shift', body: { on_shift: true } }])
    expect(wrapper.find('[data-test="shift-state"]').text()).toBe('Ishdaman')
    expect((toggle.element as HTMLInputElement).checked).toBe(true)
  })

  it('disables the toggle while pending and rolls back with an error after a failed request', async () => {
    let release: (response: Response) => void = () => undefined
    stubApi((url) => {
      if (url === '/api/staff/courier/deliveries') return json({ items: [], cash_total: 0, on_shift: true })
      if (url === '/api/staff/courier/shift') return new Promise<Response>((resolve) => { release = resolve })
      return undefined
    })
    const wrapper = await mountWith(CourierPage, setup(['courier']))
    const toggle = wrapper.find('[data-test="shift-toggle"]')
    ;(toggle.element as HTMLInputElement).checked = false
    await toggle.trigger('change')
    await flushPromises()
    expect((toggle.element as HTMLInputElement).disabled).toBe(true)
    release(fail('internal', 500))
    await flushPromises()
    expect((toggle.element as HTMLInputElement).disabled).toBe(false)
    expect((toggle.element as HTMLInputElement).checked).toBe(true)
    expect(wrapper.find('[data-test="shift-state"]').text()).toBe('Ishdaman')
    expect(wrapper.find('[data-test="shift-error"]').exists()).toBe(true)
  })

  it('hides the toggle for a non-courier viewing the page', async () => {
    stubApi((url) => (url === '/api/staff/courier/deliveries' ? json({ items: [], cash_total: 0, on_shift: false }) : undefined))
    const wrapper = await mountWith(CourierPage, setup(['operator']))
    expect(wrapper.find('[data-test="shift"]').exists()).toBe(false)
  })

  it('ignores a shift response that arrives after the session reset', async () => {
    setup(['courier'])
    const store = useCourierStore()
    let release: (value: { on_shift: boolean }) => void = () => undefined
    const client = { setShift: () => new Promise((resolve) => { release = resolve }) } as unknown as CourierApi
    const pending = store.setShift(true, client)
    store.resetForSession()
    release({ on_shift: true })
    expect(await pending).toBe(false)
    expect(store.onShift).toBe(false)
    expect(store.shiftPending).toBe(false)
  })

  it('keeps a finished toggle when a poll that started before it returns a stale shift state', async () => {
    stubApi((url) => (url === '/api/staff/courier/deliveries' ? json({ items: [], cash_total: 0, on_shift: false }) : undefined))
    const wrapper = await mountWith(CourierPage, setup(['courier']))
    const store = useCourierStore()
    let releaseList: (value: { items: Delivery[]; cash_total: number; on_shift: boolean }) => void = () => undefined
    const client = {
      list: () => new Promise((resolve) => { releaseList = resolve }),
      setShift: async () => ({ on_shift: true })
    } as unknown as CourierApi
    const poll = store.load(client)
    expect(await store.setShift(true, client)).toBe(true)
    releaseList({ items: [], cash_total: 0, on_shift: false })
    await poll
    await flushPromises()
    expect(store.onShift).toBe(true)
    expect(wrapper.find('[data-test="shift-state"]').text()).toBe('Ishdaman')
    expect((wrapper.find('[data-test="shift-toggle"]').element as HTMLInputElement).checked).toBe(true)
  })

  it('applies the polled shift state when no toggle happened during the poll', async () => {
    setup(['courier'])
    const store = useCourierStore()
    const client = { list: async () => ({ items: [], cash_total: 0, on_shift: true }) } as unknown as CourierApi
    await store.load(client)
    expect(store.onShift).toBe(true)
  })
})

describe('auto badge and hold reason', () => {
  it('shows Avto on an auto own-courier delivery and not on a manual one', async () => {
    stubApi((url) => (url.includes('couriers') ? json({ items: [] }) : undefined))
    const pinia = setup(['operator'])
    const store = useAdminOrderStore()
    store.order = { id: 'o1', status: 'out_for_delivery', delivery: delivery({ auto: true }) } as unknown as AdminOrderDetail
    const wrapper = await mountWith(OrderDelivery, pinia)
    expect(wrapper.find('[data-test="delivery-auto"]').text()).toContain('Avto')
    store.order = { id: 'o1', status: 'out_for_delivery', delivery: delivery({ auto: false }) } as unknown as AdminOrderDetail
    await flushPromises()
    expect(wrapper.find('[data-test="delivery-auto"]').exists()).toBe(false)
  })

  it('shows Avto in the Yandex block for an auto Yandex delivery', async () => {
    stubApi(() => undefined)
    const pinia = setup(['operator'])
    useAdminOrderStore().order = { id: 'o1', status: 'out_for_delivery', delivery: delivery({ provider: 'yandex', booking: 'api', auto: true, courier: null }) } as unknown as AdminOrderDetail
    const wrapper = await mountWith(OrderDelivery, pinia)
    expect(wrapper.find('[data-test="yandex-dispatch-auto"]').text()).toContain('Avto')
  })

  it('shows the on-shift state for couriers in the picker', async () => {
    stubApi((url) => (url.includes('couriers') ? json({ items: [
      { id: 'c1', name: 'Ali', telegram_linked: false, active_deliveries: 0, on_shift: true },
      { id: 'c2', name: 'Sam', telegram_linked: false, active_deliveries: 1, on_shift: false }
    ] }) : undefined))
    const pinia = setup(['operator'])
    useAdminOrderStore().order = { id: 'o1', status: 'packed', delivery: null } as unknown as AdminOrderDetail
    const wrapper = await mountWith(OrderDelivery, pinia)
    expect(wrapper.find('[data-test="assign-courier-c1"] [data-test="assign-shift"]').text()).toBe('Ishda')
    expect(wrapper.find('[data-test="assign-courier-c2"] [data-test="assign-shift"]').text()).toBe('Ishda emas')
  })

  it('shows Avto and the hold reason on board cards', async () => {
    stubApi(() => undefined)
    const pinia = setup(['operator'])
    const auto = await mountWith(OperationsCard, pinia, { card: card({ status: 'out_for_delivery', delivery_auto: true }), fresh: false })
    expect(auto.find('[data-test="card-auto"]').text()).toContain('Avto')
    expect(auto.find('[data-test="card-hold"]').exists()).toBe(false)
    const held = await mountWith(OperationsCard, pinia, { card: card({ dispatch_hold: 'no_courier' }), fresh: false })
    expect(held.find('[data-test="card-hold"]').text()).toBe('Avto: boʻsh kuryer yoʻq')
    expect(held.find('[data-test="card-auto"]').exists()).toBe(false)
    const plain = await mountWith(OperationsCard, pinia, { card: card(), fresh: false })
    expect(plain.find('[data-test="card-hold"]').exists()).toBe(false)
  })

  it('labels the needs_operator and error holds in every locale', async () => {
    stubApi(() => undefined)
    const pinia = setup(['operator'])
    const operator = await mountWith(OperationsCard, pinia, { card: card({ dispatch_hold: 'needs_operator' }), fresh: false })
    expect(operator.find('[data-test="card-hold"]').text()).toBe('Avto: operator biriktirsin')
    const failed = await mountWith(OperationsCard, pinia, { card: card({ dispatch_hold: 'error' }), fresh: false })
    expect(failed.find('[data-test="card-hold"]').text()).toBe('Avto: xato, qoʻlda biriktiring')
    expect(messages.ru.dispatch.hold.needs_operator).toBe('Авто: назначит оператор')
    expect(messages.ru.dispatch.hold.error).toBe('Авто: ошибка, назначьте вручную')
    expect(messages.en.dispatch.hold.needs_operator).toBe('Auto: operator must assign')
    expect(messages.en.dispatch.hold.error).toBe('Auto: failed, assign by hand')
  })

  it('hides the hold once a courier or a delivery provider is set or the order is not packed', async () => {
    stubApi(() => undefined)
    const pinia = setup(['operator'])
    const withCourier = await mountWith(OperationsCard, pinia, { card: card({ dispatch_hold: 'no_courier', courier: { id: 'c1', name: 'Ali', delivery_status: 'assigned' } }), fresh: false })
    expect(withCourier.find('[data-test="card-courier"]').exists()).toBe(true)
    expect(withCourier.find('[data-test="card-hold"]').exists()).toBe(false)
    const withProvider = await mountWith(OperationsCard, pinia, { card: card({ dispatch_hold: 'yandex_manual', delivery_provider: 'yandex' }), fresh: false })
    expect(withProvider.find('[data-test="card-hold"]').exists()).toBe(false)
    const notPacked = await mountWith(OperationsCard, pinia, { card: card({ status: 'picking', dispatch_hold: 'no_courier' }), fresh: false })
    expect(notPacked.find('[data-test="card-hold"]').exists()).toBe(false)
  })

  it('opens the order when the card itself is tapped, but not when a button on it is', async () => {
    stubApi(() => undefined)
    const pinia = setup(['operator'])
    const wrapper = await mountWith(OperationsCard, pinia, { card: card({ id: 'o7', customer: { first_name: 'Ali', phone: '+998901112233' } }), fresh: false })
    await wrapper.find('[data-test="card-total"]').trigger('click')
    expect(wrapper.emitted('open')).toEqual([['o7']])
    await wrapper.find('[data-test="card-call"]').trigger('click')
    expect(wrapper.emitted('open')).toHaveLength(1)
    await wrapper.find('[data-test="card-details"]').trigger('click')
    expect(wrapper.emitted('open')).toEqual([['o7'], ['o7']])
  })

  it('folds equal amounts, equal ages and the stuck pill under late into one line each', async () => {
    stubApi(() => undefined)
    const pinia = setup(['operator'])
    const same = await mountWith(OperationsCard, pinia, { card: card({ id: 'o8', age_minutes: 1645, status_minutes: 1645, flags: ['late', 'stuck'], customer: { first_name: 'Ali', phone: '+998901112233' } }), fresh: false })
    expect(same.find('[data-test="card-total"]').text()).toBe('68 000 soʻm · Naqd')
    expect(same.find('[data-test="card-due"]').exists()).toBe(false)
    expect(same.find('[data-test="card-age"]').text()).toBe('1 kun 3 soat')
    expect(same.find('[data-test="card-status-age"]').exists()).toBe(false)
    expect(same.find('[data-test="flag-late"]').exists()).toBe(true)
    expect(same.find('[data-test="flag-stuck"]').exists()).toBe(false)
    const call = same.find('.ops-card__head [data-test="card-call"]')
    expect(call.attributes('aria-label')).toBe('Aliga qoʻngʻiroq qilish')
    expect(call.text()).toBe('')
    const differs = await mountWith(OperationsCard, pinia, { card: card({ id: 'o9', amount_due: 20000, flags: ['stuck'] }), fresh: false })
    expect(differs.find('[data-test="card-due"]').exists()).toBe(true)
    expect(differs.find('[data-test="card-method"]').text()).toBe('Naqd')
    expect(differs.find('[data-test="card-status-age"]').text()).toBe('Holatda 5 daq')
    expect(differs.find('[data-test="flag-stuck"]').exists()).toBe(true)
  })
})
