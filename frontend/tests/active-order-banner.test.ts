// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import ActiveOrderBanner from '../src/ui/customer/orders/ActiveOrderBanner.vue'
import { messages } from '../src/core/i18n'
import { activeOrdersPollMs, useActiveOrdersStore } from '../src/core/stores/activeOrders'
import { useSessionStore } from '../src/core/stores/session'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const row = (id: string, number: number, status: string) => ({ id, number, status, placed_at: '2026-11-19T05:30:00Z', total: 1000 })

async function mountAt(path: string, orders: unknown[], roles: string[] | null = ['customer']) {
  const fetchFn = vi.fn(async (url: string) => (url === '/api/orders' ? json({ items: orders, next_cursor: null }) : json({ code: 'not_found', message: 'x', fields: null }, 404)))
  vi.stubGlobal('fetch', fetchFn)
  setActivePinia(createPinia())
  if (roles) useSessionStore().$patch({ status: 'signed_in', me: { id: 'u1', store_id: 's1', username: null, phone: '+998901234567', roles, locale: 'uz' } })
  else useSessionStore().$patch({ status: 'signed_out' })
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: empty },
      { path: '/checkout', name: 'customer-checkout', component: empty },
      { path: '/orders/:id', name: 'customer-order', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(ActiveOrderBanner, { global: { plugins: [createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), router], stubs: { 'q-icon': true } } })
  await flushPromises()
  return { wrapper, router, fetchFn }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('active order banner', () => {
  it('shows the newest order still in progress, counts the others and links to it', async () => {
    const { wrapper } = await mountAt('/', [row('o3', 103, 'picking'), row('o2', 102, 'delivered'), row('o1', 101, 'out_for_delivery')])
    const banner = wrapper.get('[data-test="active-order"]')
    expect(banner.get('[data-test="active-order-text"]').text()).toBe('Buyurtma № 103 · Yigʻilmoqda')
    expect(banner.get('[data-test="active-order-more"]').text()).toBe('+1')
    expect(banner.attributes('href')).toBe('/orders/o3')
  })

  it('stays hidden with no order in progress, for guests, on checkout and on that order’s own page', async () => {
    const done = await mountAt('/', [row('o2', 102, 'delivered'), row('o1', 101, 'cancelled')])
    expect(done.wrapper.find('[data-test="active-order"]').exists()).toBe(false)
    const guest = await mountAt('/', [row('o3', 103, 'picking')], null)
    expect(guest.wrapper.find('[data-test="active-order"]').exists()).toBe(false)
    expect(guest.fetchFn).not.toHaveBeenCalled()
    const checkout = await mountAt('/checkout', [row('o3', 103, 'picking')])
    expect(checkout.wrapper.find('[data-test="active-order"]').exists()).toBe(false)
    const own = await mountAt('/orders/o3', [row('o3', 103, 'picking')])
    expect(own.wrapper.find('[data-test="active-order"]').exists()).toBe(false)
    await own.router.push('/')
    await flushPromises()
    expect(own.wrapper.find('[data-test="active-order"]').exists()).toBe(true)
  })

  it('refreshes on a timer and disappears once the order is delivered', async () => {
    vi.useFakeTimers()
    const orders = [row('o3', 103, 'packed')]
    const { wrapper, fetchFn } = await mountAt('/', orders)
    expect(wrapper.get('[data-test="active-order-text"]').text()).toContain('Tayyor')
    orders[0] = row('o3', 103, 'delivered')
    vi.advanceTimersByTime(activeOrdersPollMs)
    await flushPromises()
    expect(fetchFn).toHaveBeenCalledTimes(2)
    expect(wrapper.find('[data-test="active-order"]').exists()).toBe(false)
    expect(useActiveOrdersStore().items).toEqual([])
    wrapper.unmount()
  })
})
