// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter, createWebHistory } from 'vue-router'
import { Quasar } from 'quasar'
import PickQueuePage from '../src/ui/staff/picking/PickQueuePage.vue'
import SlipPage from '../src/ui/staff/picking/SlipPage.vue'
import StaffHomePage from '../src/ui/staff/StaffHomePage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { useOutgoingOrdersStore } from '../src/core/stores/outgoingOrders'
import { usePickQueueStore } from '../src/core/stores/picking'
import type { OutgoingItem, PickingApi } from '../src/core/api/picking'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const queueItems = [
  { id: 'q1', number: 11, placed_at: '2026-11-19T09:30:00Z', customer_first_name: 'Zara', item_count: 3, picked_count: 0, status: 'confirmed', picker: null },
  { id: 'q2', number: 12, placed_at: '2026-11-19T09:40:00Z', customer_first_name: 'Sam', item_count: 1, picked_count: 0, status: 'confirmed', picker: null }
]
function item(over: Partial<OutgoingItem>): OutgoingItem {
  return { id: 's1', number: 21, status: 'packed', customer_first_name: 'Ali', landmark: 'Bozor yonida', total: 28000, payment_method: 'cash', bag_count: 2, since: new Date(Date.now() - 7 * 60000).toISOString(), delivery: null, ...over }
}
const failedItem = item({ id: 's2', number: 22, status: 'delivery_failed', delivery: { provider: 'own', status: 'failed', courier_id: 'c1', courier_name: 'Sam', courier_phone: null } })
const taxiItem = item({ id: 'w1', number: 31, delivery: { provider: 'outside', status: 'assigned', courier_id: null, courier_name: 'Damas 123', courier_phone: '+998901112233' } })
const ownItem = item({ id: 'w2', number: 32, status: 'out_for_delivery', delivery: { provider: 'own', status: 'picked_up', courier_id: 'c1', courier_name: 'Sam', courier_phone: '+998907770000' } })
const yandexItem = item({ id: 'w3', number: 33, delivery: { provider: 'yandex', status: 'assigned', courier_id: null, courier_name: null, courier_phone: null } })
const outgoingBody = { to_send: [item({}), failedItem], on_the_way: [taxiItem, ownItem, yandexItem] }
const slip = {
  id: 's1', number: 21, status: 'packed', placed_at: '2026-11-19T09:30:00Z', customer: { first_name: 'Ali', phone: null },
  address: { landmark: 'Bozor yonida', street: null, house: null, phone: null }, note: null, lines: [], changes: [],
  original_subtotal: 18000, subtotal: 18000, delivery_fee: 10000, total: 28000, payment_method: 'cash', payment_status: 'unpaid',
  amount_to_collect: 28000, bag_count: 2, packed_at: '2026-11-19T10:05:00Z', packer_name: 'Ali'
}

type Reply = Response | undefined
const calls: string[] = []
const mounted: { unmount: () => void }[] = []
function stub(handler: (url: string) => Reply) {
  calls.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    calls.push(url)
    return handler(url) ?? fail('internal', 500)
  }))
}
const outgoingCalls = () => calls.filter((url) => url.endsWith('/staff/picking/outgoing')).length
const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' }, OrderChatButton: true, SelfDeliverButton: true }
const empty = { template: '<div />' }

async function mountAt(component: unknown, path: string, roles: string[]) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', store_id: 's1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/staff', name: 'staff', component: empty },
      { path: '/staff/picking', name: 'staff-picking', component: empty },
      { path: '/staff/picking/:id/slip', name: 'staff-pick-slip', component: empty },
      { path: '/staff/picking/:id', name: 'staff-pick-list', component: empty },
      { path: '/:rest(.*)*', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof PickQueuePage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

function workApi(outgoing: () => Reply = () => json(outgoingBody)) {
  stub((url) => {
    if (url.endsWith('/staff/picking/queue')) return json({ items: queueItems })
    if (url.endsWith('/staff/picking/outgoing')) return outgoing()
    return undefined
  })
}

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('orders in work page', () => {
  it('renders three sections with counts from the two requests', async () => {
    workApi()
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    expect(wrapper.get('[data-test="orders-title"]').text()).toBe('Buyurtmalar')
    expect(wrapper.get('[data-test="orders-section-pick"]').text()).toContain('Yigʻish kerak')
    expect(wrapper.get('[data-test="orders-section-send"]').text()).toContain('Joʻnatish kerak')
    expect(wrapper.get('[data-test="orders-section-way"]').text()).toContain('Yoʻlda')
    expect(wrapper.get('[data-test="orders-count-pick"]').text()).toBe('2')
    expect(wrapper.get('[data-test="orders-count-send"]').text()).toBe('2')
    expect(wrapper.get('[data-test="orders-count-way"]').text()).toBe('3')
    expect(wrapper.findAll('[data-test="pick-queue-row"]')).toHaveLength(2)
    expect(wrapper.findAll('[data-test="orders-send-row"]')).toHaveLength(2)
    expect(wrapper.findAll('[data-test="orders-way-row"]')).toHaveLength(3)
    expect(wrapper.get('[data-test="orders-section-send"]').classes()).toContain('pick-queue__section--urgent')
  })

  it('links a to-send row to the slip page and shows who, where, bags, wait and total', async () => {
    workApi()
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    const link = wrapper.get('[data-test="orders-send-s1"]')
    expect(link.attributes('href')).toBe('/staff/picking/s1/slip')
    expect(link.text()).toBe('Joʻnatish')
    const row = wrapper.findAll('[data-test="orders-send-row"]')[0]!
    expect(row.text()).toContain('№ 21')
    expect(row.text()).toContain('Ali')
    expect(row.text()).toContain('Bozor yonida')
    expect(row.get('[data-test="orders-send-bags"]').attributes('aria-label')).toBe('2 ta paket')
    expect(row.get('[data-test="orders-send-since"]').text()).toBe('7 daq')
    expect(row.get('[data-test="orders-send-since"]').attributes('title')).toBe('7 daq oldin qadoqlangan')
    expect(row.text()).toContain('28 000')
    expect(row.find('[data-test="orders-send-failed"]').exists()).toBe(false)
  })

  it('marks a failed delivery with a danger pill and the same send button', async () => {
    workApi()
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    const row = wrapper.findAll('[data-test="orders-send-row"]')[1]!
    const pill = row.get('[data-test="orders-send-failed"]')
    expect(pill.text()).toBe('Yetkazilmadi')
    expect(pill.classes()).toContain('status-pill--danger')
    expect(wrapper.get('[data-test="orders-send-s2"]').attributes('href')).toBe('/staff/picking/s2/slip')
  })

  it('shows courier, taxi phone link, yandex badge and status on the way', async () => {
    workApi()
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    const [taxi, own, yandex] = wrapper.findAll('[data-test="orders-way-row"]')
    expect(taxi!.get('[data-test="orders-way-courier"]').text()).toBe('Damas 123')
    expect(taxi!.get('[data-test="orders-way-phone"]').attributes('href')).toBe('tel:+998901112233')
    expect(taxi!.get('[data-test="orders-way-status"]').text()).toBe('Kuryerga berildi')
    expect(own!.get('[data-test="orders-way-courier"]').text()).toBe('Sam')
    expect(own!.find('[data-test="orders-way-phone"]').exists()).toBe(false)
    expect(own!.find('[data-test="orders-way-status"]').exists()).toBe(false)
    expect(yandex!.get('[data-test="orders-way-yandex"]').text()).toBe('Yandex')
    const open = wrapper.get('[data-test="orders-open-w1"]')
    expect(open.attributes('aria-label')).toBe('Ochish')
    expect(open.attributes('href')).toBe('/staff/picking/w1/slip')
  })

  it('opens the slip when an on-the-way card is tapped, but not when its call button is', async () => {
    workApi()
    const { wrapper, router } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    const taxi = wrapper.findAll('[data-test="orders-way-row"]')[0]!
    const phone = taxi.get('[data-test="orders-way-phone"]')
    expect(phone.attributes('aria-label')).toBe('Kuryerga qoʻngʻiroq qilish')
    phone.element.addEventListener('click', (event) => event.preventDefault())
    await phone.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking')
    await taxi.get('[data-test="orders-way-line"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking/w1/slip')
  })

  it('shows a pick row as one line with the progress and a compact age', async () => {
    workApi()
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    const row = wrapper.findAll('[data-test="pick-queue-row"]')[0]!
    expect(row.get('[data-test="pick-queue-line"]').text()).toBe('№ 11 · 0/3')
    expect(row.get('[data-test="pick-queue-age"]').text()).not.toContain('daqiqa')
  })

  it('shows one muted line per empty section', async () => {
    stub((url) => {
      if (url.endsWith('/staff/picking/queue')) return json({ items: [] })
      if (url.endsWith('/staff/picking/outgoing')) return json({ to_send: [], on_the_way: [] })
      return undefined
    })
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    expect(wrapper.find('[data-test="pick-queue-empty"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="orders-send-empty"]').text()).toBe('Joʻnatilishi kerak boʻlgan buyurtma yoʻq.')
    expect(wrapper.get('[data-test="orders-way-empty"]').text()).toBe('Yoʻlda buyurtma yoʻq.')
    expect(wrapper.get('[data-test="orders-section-send"]').classes()).not.toContain('pick-queue__section--urgent')
  })

  it('keeps the queue when the outgoing request fails and retries from the inline error', async () => {
    let ok = false
    workApi(() => (ok ? json(outgoingBody) : fail('internal', 500)))
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    expect(wrapper.findAll('[data-test="pick-queue-row"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="pick-queue-load-error"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="orders-send-error"]').text()).toContain('Joʻnatiladigan buyurtmalarni yuklab boʻlmadi.')
    expect(wrapper.find('[data-test="orders-way-error"]').exists()).toBe(true)
    ok = true
    await wrapper.get('[data-test="orders-send-retry"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="orders-send-error"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="orders-send-row"]')).toHaveLength(2)
    expect(wrapper.findAll('[data-test="orders-way-row"]')).toHaveLength(3)
  })

  it('has a chip per section whose scroll target exists', async () => {
    workApi()
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    const chips = wrapper.get('[data-test="orders-chips"]').findAll('button')
    expect(chips.map((chip) => chip.text())).toEqual(['Yigʻish kerak2', 'Joʻnatish kerak2', 'Yoʻlda3'])
    const scrolled: string[] = []
    for (const chip of chips) {
      const target = document.getElementById(chip.attributes('aria-controls') ?? '')
      expect(target).not.toBeNull()
      target!.scrollIntoView = () => { scrolled.push(target!.id) }
      await chip.trigger('click')
    }
    expect(scrolled).toEqual(['orders-to-pick', 'orders-to-send', 'orders-on-the-way'])
  })

  it('refreshes both requests on the timer and when the tab becomes visible, and stops on unmount', async () => {
    vi.useFakeTimers()
    workApi()
    const { wrapper } = await mountAt(PickQueuePage, '/staff/picking', ['picker'])
    expect(outgoingCalls()).toBe(1)
    await vi.advanceTimersByTimeAsync(30000)
    expect(outgoingCalls()).toBe(2)
    expect(calls.filter((url) => url.endsWith('/staff/picking/queue'))).toHaveLength(2)
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(outgoingCalls()).toBe(3)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(60000)
    document.dispatchEvent(new Event('visibilitychange'))
    expect(outgoingCalls()).toBe(3)
  })
})

describe('outgoing orders store', () => {
  function client(outgoing: PickingApi['outgoing']): PickingApi {
    return { outgoing } as unknown as PickingApi
  }

  it('keeps old data when a later refresh fails', async () => {
    setActivePinia(createPinia())
    const store = useOutgoingOrdersStore()
    await store.load(client(async () => outgoingBody))
    await store.refresh(client(async () => { throw new Error('offline') }))
    expect(store.state).toBe('ready')
    expect(store.toSend.map((row) => row.id)).toEqual(['s1', 's2'])
    expect(store.onTheWay).toHaveLength(3)
  })

  it('reports an error on a failed first load and ignores an out-of-order response', async () => {
    setActivePinia(createPinia())
    const store = useOutgoingOrdersStore()
    await store.load(client(async () => { throw new Error('offline') }))
    expect(store.state).toBe('error')
    let release: (value: typeof outgoingBody) => void = () => undefined
    const slow = store.load(client(() => new Promise((resolve) => { release = resolve })))
    await store.load(client(async () => ({ to_send: [], on_the_way: [taxiItem] })))
    release(outgoingBody)
    await slow
    expect(store.toSend).toHaveLength(0)
    expect(store.onTheWay.map((row) => row.id)).toEqual(['w1'])
  })

  it('is cleared with the session', async () => {
    setActivePinia(createPinia())
    const store = useOutgoingOrdersStore()
    await store.load(client(async () => outgoingBody))
    stub(() => json({}))
    await useSessionStore().logout()
    expect(store.toSend).toHaveLength(0)
    expect(store.onTheWay).toHaveLength(0)
    expect(store.state).toBe('idle')
  })
})

describe('staff home attention', () => {
  it('shows the banner and the tile badge to a picker with waiting orders', async () => {
    workApi()
    const { wrapper } = await mountAt(StaffHomePage, '/staff', ['picker'])
    const banner = wrapper.get('[data-test="staff-home-send-banner"]')
    expect(banner.text()).toBe('2 ta buyurtma joʻnatilishini kutmoqda')
    expect(banner.attributes('href')).toBe('/staff/picking')
    const tile = wrapper.get('[data-test="tile-picking"]')
    expect(tile.text()).toContain('Buyurtmalar')
    expect(tile.get('[data-test="tile-badge"]').text()).toBe('4')
  })

  it('hides the banner and the badge when nothing waits', async () => {
    stub((url) => {
      if (url.endsWith('/staff/picking/queue')) return json({ items: [] })
      if (url.endsWith('/staff/picking/outgoing')) return json({ to_send: [], on_the_way: [ownItem] })
      return undefined
    })
    const { wrapper } = await mountAt(StaffHomePage, '/staff', ['picker'])
    expect(wrapper.find('[data-test="staff-home-send-banner"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="tile-badge"]').exists()).toBe(false)
  })

  it('makes no request for a cashier and shows nothing of a previous picker', async () => {
    workApi()
    const { wrapper } = await mountAt(StaffHomePage, '/staff', ['cashier'])
    useOutgoingOrdersStore().toSend = [item({})]
    usePickQueueStore().items = queueItems
    await flushPromises()
    expect(calls).toHaveLength(0)
    expect(wrapper.find('[data-test="staff-home-send-banner"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="tile-badge"]').exists()).toBe(false)
  })

  it('refreshes every 30 s and stops on unmount', async () => {
    vi.useFakeTimers()
    workApi()
    const { wrapper } = await mountAt(StaffHomePage, '/staff', ['picker'])
    expect(outgoingCalls()).toBe(1)
    await vi.advanceTimersByTimeAsync(30000)
    expect(outgoingCalls()).toBe(2)
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(60000)
    expect(outgoingCalls()).toBe(2)
  })
})

describe('slip page for a packed unsent order', () => {
  function slipApi(delivery: unknown) {
    stub((url) => {
      if (url.endsWith('/orders/s1/slip')) return json(slip)
      if (url.endsWith('/staff/picking/couriers')) return json({ items: [] })
      if (url.endsWith('/orders/s1/delivery')) return json({ order_status: 'packed', delivery })
      return undefined
    })
  }

  it('says the order stays in the list and links back to the orders', async () => {
    slipApi(null)
    const { wrapper, router } = await mountAt(SlipPage, '/staff/picking/s1/slip', ['picker'])
    expect(wrapper.get('[data-test="send-stays"]').text()).toBe('Keyinroq joʻnatsangiz, buyurtma «Joʻnatish kerak» roʻyxatida turadi.')
    const link = wrapper.get('[data-test="send-back-to-orders"]')
    expect(link.text()).toBe('Buyurtmalarga qaytish')
    expect(link.attributes('href')).toBe('/staff/picking')
    await wrapper.get('[data-test="slip-back"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking')
  })

  it('drops the line once the order is with a courier and keeps the next-order button', async () => {
    slipApi({ provider: 'own', status: 'assigned', courier_id: 'c1', courier_name: 'Sam', courier_phone: null, link_url: null })
    const { wrapper } = await mountAt(SlipPage, '/staff/picking/s1/slip', ['picker'])
    expect(wrapper.find('[data-test="send-stays"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="send-next"]').exists()).toBe(true)
  })
})

describe('slip back button after packing', () => {
  it('goes to the orders screen and not back into the finished pick list', async () => {
    stub((url) => {
      if (url.endsWith('/orders/s1/slip')) return json(slip)
      if (url.endsWith('/staff/picking/couriers')) return json({ items: [] })
      if (url.endsWith('/orders/s1/delivery')) return json({ order_status: 'packed', delivery: null })
      return undefined
    })
    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({ history: createWebHistory(), routes: [{ path: '/staff/picking', component: empty }, { path: '/staff/picking/:id/slip', component: empty }, { path: '/:rest(.*)*', component: empty }] })
    await router.push('/staff/picking/s1')
    await router.push('/staff/picking/s1/slip')
    const page = mount(SlipPage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
    mounted.push(page)
    await flushPromises()
    expect(router.options.history.state.back).toBe('/staff/picking/s1')
    await page.get('[data-test="slip-back"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking')
  })
})
