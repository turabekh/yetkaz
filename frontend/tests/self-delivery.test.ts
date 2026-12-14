// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import SlipPage from '../src/ui/staff/picking/SlipPage.vue'
import CourierPage from '../src/ui/staff/courier/CourierPage.vue'
import StaffHomePage from '../src/ui/staff/StaffHomePage.vue'
import StaffPage from '../src/ui/admin/StaffPage.vue'
import OrderDelivery from '../src/ui/admin/orders/OrderDelivery.vue'
import { messages } from '../src/core/i18n'
import { courierRoles, hasAnyRole } from '../src/core/auth/access'
import { withAllRounder } from '../src/core/domain/staff'
import { useSessionStore } from '../src/core/stores/session'
import { useCourierStore } from '../src/core/stores/courier'
import { useAdminOrderStore } from '../src/core/stores/adminOrders'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const slip = {
  id: 'o1', number: 7, status: 'packed', placed_at: '2026-11-19T09:30:00Z', customer: { first_name: 'Zara', phone: '+998 90 123 45 67' },
  address: { landmark: 'Bozor yonida', street: 'Navoiy', house: '12', phone: null }, note: null, lines: [], changes: [],
  original_subtotal: 18000, subtotal: 18000, delivery_fee: 10000, total: 28000, payment_method: 'cash', payment_status: 'unpaid',
  amount_to_collect: 28000, bag_count: 2, packed_at: '2026-11-19T10:05:00Z', packer_name: 'Ali'
}
const delivery = {
  id: 'd1', order_id: 'o1', order_number: 7, order_status: 'out_for_delivery', provider: 'own', status: 'picked_up',
  courier: { id: 'u1', name: 'ali', phone: null }, customer_first_name: 'Zara', customer_phone: null,
  address: { lat: null, lng: null, landmark: 'Bozor yonida', street: null, house: null, phone: null }, bag_count: 2,
  payment_method: 'cash', payment_status: 'unpaid', total: 28000, amount_to_collect: 28000, cash_expected: 28000, cash_collected: null,
  problem: null, assigned_at: '2026-11-19T10:06:00Z', picked_up_at: '2026-11-19T10:06:00Z', delivered_at: null, failed_at: null
}

const calls: { url: string; method: string }[] = []
const mounted: { unmount: () => void }[] = []
function stub(handler: (url: string, method: string) => Response | Promise<Response> | undefined) {
  calls.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    calls.push({ url, method })
    return (await handler(url, method)) ?? fail('internal', 500)
  }))
}
const takeCalls = () => calls.filter((call) => call.method === 'POST' && call.url.endsWith('/staff/courier/orders/o1/take'))
const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' }, OrderChatButton: true, YandexAssign: true }
const empty = { template: '<div />' }

async function mountAt(component: unknown, path: string, roles: string[], locale = 'uz') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', store_id: 's1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/staff/courier', name: 'staff-courier', component: empty },
      { path: '/staff/picking/:id/slip', name: 'staff-pick-slip', component: empty },
      { path: '/:rest(.*)*', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof SlipPage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('self delivery from the packing slip', () => {
  it('takes the packed order and opens the courier page with that delivery', async () => {
    stub((url, method) => (url.endsWith('/orders/o1/slip') ? json(slip) : method === 'POST' && url.endsWith('/orders/o1/take') ? json(delivery) : undefined))
    const { wrapper, router } = await mountAt(SlipPage, '/staff/picking/o1/slip', ['picker'])
    const button = wrapper.get('[data-test="self-deliver-action"]')
    expect(button.text()).toContain('Oʻzim yetkazaman')
    await button.trigger('click')
    await flushPromises()
    expect(takeCalls()).toHaveLength(1)
    expect(router.currentRoute.value.name).toBe('staff-courier')
    expect(useCourierStore().items.map((item) => item.id)).toEqual(['d1'])
  })

  it('disables the button while the request is pending and sends it once', async () => {
    let release: (value: Response) => void = () => undefined
    stub((url, method) => (url.endsWith('/orders/o1/slip') ? json(slip) : method === 'POST' ? new Promise<Response>((resolve) => { release = resolve }) : undefined))
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/o1/slip', ['picker'])
    const button = wrapper.get('[data-test="self-deliver-action"]')
    await button.trigger('click')
    await flushPromises()
    expect(button.attributes('disabled')).toBeDefined()
    await button.trigger('click')
    expect(takeCalls()).toHaveLength(1)
    release(json(delivery))
    await flushPromises()
  })

  it('shows the translated error on 409 and stays on the slip', async () => {
    stub((url, method) => (url.endsWith('/orders/o1/slip') ? json(slip) : method === 'POST' ? fail('delivery.self_delivery_disabled', 409) : undefined))
    const { wrapper, router } = await mountAt(SlipPage, '/staff/picking/o1/slip', ['picker'])
    await wrapper.get('[data-test="self-deliver-action"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="self-deliver-error"]').text()).toBe('Oʻzi yetkazish oʻchirilgan. Administratorga ayting.')
    expect(router.currentRoute.value.path).toBe('/staff/picking/o1/slip')
    expect(wrapper.get('[data-test="self-deliver-action"]').attributes('disabled')).toBeUndefined()
  })

  it('hides the action when the order is no longer packed or the role cannot deliver', async () => {
    stub((url) => (url.endsWith('/orders/o1/slip') ? json({ ...slip, status: 'out_for_delivery' }) : undefined))
    const sent = await mountAt(SlipPage, '/staff/picking/o1/slip', ['picker'])
    expect(sent.wrapper.find('[data-test="self-deliver-action"]').exists()).toBe(false)
    stub((url) => (url.endsWith('/orders/o1/slip') ? json(slip) : undefined))
    const cashier = await mountAt(SlipPage, '/staff/picking/o1/slip', ['cashier'])
    expect(cashier.wrapper.find('[data-test="self-deliver-action"]').exists()).toBe(false)
  })

  it('has the error text in every language', () => {
    for (const locale of ['uz', 'ru', 'en'] as const) {
      const catalogue = messages[locale] as unknown as { errors: { delivery: Record<string, string> }; selfDelivery: { action: string } }
      expect(catalogue.errors.delivery.self_delivery_disabled).toBeTruthy()
      expect(catalogue.selfDelivery.action).toBeTruthy()
    }
  })
})

describe('self delivery from the admin order', () => {
  async function mountOrder(status: string) {
    stub((url, method) => (method === 'POST' && url.endsWith('/orders/o1/take') ? json(delivery) : url.includes('/couriers') ? json({ items: [] }) : undefined))
    const pinia = createPinia()
    setActivePinia(pinia)
    const session = useSessionStore()
    session.status = 'signed_in'
    session.me = { id: 'u1', store_id: 's1', username: 'sam', roles: ['admin'], locale: 'uz', impersonator: null } as unknown as Me
    useAdminOrderStore().order = { id: 'o1', number: 7, status, delivery: null } as never
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/staff/courier', name: 'staff-courier', component: empty }, { path: '/:rest(.*)*', component: empty }] })
    await router.push('/admin/orders/o1')
    const wrapper = mount(OrderDelivery, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'ru', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
    mounted.push(wrapper)
    await flushPromises()
    return { wrapper, router }
  }

  it.each(['packed', 'delivery_failed'])('offers the action on a %s order and goes to the courier page', async (status) => {
    const { wrapper, router } = await mountOrder(status)
    const button = wrapper.get('[data-test="assign-panel"] [data-test="self-deliver-action"]')
    expect(button.text()).toContain('Доставлю сам')
    await button.trigger('click')
    await flushPromises()
    expect(takeCalls()).toHaveLength(1)
    expect(router.currentRoute.value.name).toBe('staff-courier')
  })

  it('does not offer the action on an order that is still being picked', async () => {
    const { wrapper } = await mountOrder('picking')
    expect(wrapper.find('[data-test="self-deliver-action"]').exists()).toBe(false)
  })
})

describe('picker on the courier screens', () => {
  it('lets a picker into the courier route and shows the home tile', async () => {
    expect(hasAnyRole(['picker'], courierRoles)).toBe(true)
    expect(hasAnyRole(['cashier'], courierRoles)).toBe(false)
    stub(() => undefined)
    const { wrapper } = await mountAt(StaffHomePage, '/staff', ['picker'])
    expect(wrapper.get('[data-test="tile-courier"]').attributes('href')).toBe('/staff/courier')
    const cashier = await mountAt(StaffHomePage, '/staff', ['cashier'])
    expect(cashier.wrapper.find('[data-test="tile-courier"]').exists()).toBe(false)
  })

  it('shows a picker the delivery without the shift toggle', async () => {
    stub((url) => (url.endsWith('/staff/courier/deliveries') ? json({ items: [delivery], cash_total: 0, on_shift: false }) : undefined))
    const { wrapper } = await mountAt(CourierPage, '/staff/courier', ['picker'])
    expect(wrapper.find('[data-test="shift-toggle"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="courier-card"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="action-delivered"]').text()).toBe('Yetkazdim')
    expect(calls.some((call) => call.url.endsWith('/staff/courier/shift'))).toBe(false)
  })

  it('shows a picker a plain empty state and keeps the toggle for couriers', async () => {
    stub((url) => (url.endsWith('/staff/courier/deliveries') ? json({ items: [], cash_total: 0, on_shift: false }) : undefined))
    const picker = await mountAt(CourierPage, '/staff/courier', ['picker'])
    expect(picker.wrapper.get('[data-test="courier-empty"]').text()).toBe('Hozir yetkaziladigan buyurtma yoʻq.')
    const courier = await mountAt(CourierPage, '/staff/courier', ['picker', 'courier'])
    expect(courier.wrapper.find('[data-test="shift-toggle"]').exists()).toBe(true)
  })
})

describe('all-rounder preset on the staff form', () => {
  const checked = (wrapper: Awaited<ReturnType<typeof mountAt>>['wrapper'], role: string) =>
    (wrapper.get(`[data-test="staff-role-${role}"]`).element as HTMLInputElement).checked

  it('ticks operator, picker, courier and cashier and leaves the boxes editable', async () => {
    stub((url) => (url.includes('/staff') ? json({ items: [] }) : undefined))
    const { wrapper } = await mountAt(StaffPage, '/admin/staff', ['admin'])
    await wrapper.get('[data-test="staff-add"]').trigger('click')
    expect(wrapper.get('[data-test="staff-all-rounder"]').text()).toContain('Universal xodim (hammasini bajaradi)')
    expect(wrapper.get('[data-test="staff-all-rounder-hint"]').text()).toBe('Bu xodim buyurtma qabul qiladi, yigʻadi, yetkazadi va sotadi.')
    await wrapper.get('[data-test="staff-all-rounder"]').trigger('click')
    for (const role of ['operator', 'picker', 'courier', 'cashier']) expect(checked(wrapper, role)).toBe(true)
    expect(checked(wrapper, 'admin')).toBe(false)
    expect(wrapper.find('[data-test="staff-role-owner"]').exists()).toBe(false)
    await wrapper.get('[data-test="staff-role-cashier"]').setValue(false)
    expect(checked(wrapper, 'cashier')).toBe(false)
    expect(checked(wrapper, 'picker')).toBe(true)
  })

  it('adds only assignable roles and keeps what was already ticked', () => {
    expect(withAllRounder(['admin', 'picker'], ['admin', 'operator', 'picker', 'courier', 'cashier'])).toEqual(['admin', 'picker', 'operator', 'courier', 'cashier'])
    expect(withAllRounder([], ['picker', 'courier'])).toEqual(['picker', 'courier'])
  })
})
