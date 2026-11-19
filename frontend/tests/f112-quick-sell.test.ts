// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import QuickSellPage from '../src/ui/staff/sales/QuickSellPage.vue'
import SalesPage from '../src/ui/staff/sales/SalesPage.vue'
import StaffHomePage from '../src/ui/staff/StaffHomePage.vue'
import StaffLayout from '../src/ui/staff/StaffLayout.vue'
import { messages } from '../src/core/i18n'
import { routes } from '../src/router/routes'
import { installGuards } from '../src/router/guards'
import { useSessionStore } from '../src/core/stores/session'
import { useQuickSellStore } from '../src/core/stores/quickSell'
import { useSalesStore } from '../src/core/stores/sales'
import { createApiClient } from '../src/core/api/client'
import { changeDue, lineTotal, parseWeight } from '../src/core/domain/quickSell'
import type { Me } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const bread = { id: 'p1', name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece', step: '1.000', is_weighed: false, price: 4000, active: true, barcodes: ['1111'] }
const apples = { id: 'p2', name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg', step: '0.001', is_weighed: true, price: 12345, active: true, barcodes: ['2222'] }
const products: Record<string, typeof bread> = { '1111': bread, '2222': apples }

function sale(overrides: Record<string, unknown> = {}) {
  return {
    id: 's1', number: 17, status: 'completed', payment_method: 'cash', total: 8000, completed_at: '2026-11-18T08:00:00Z',
    cashier: { id: 'u1', username: 'ali' }, void_reason: null, voided_at: null,
    lines: [{ product_id: 'p1', name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece', qty: '2.000', unit_price: 4000, line_total: 8000 }],
    ...overrides
  }
}

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response> | undefined

function stubApi(handler: Handler = () => undefined) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = await handler(url, init)
    if (handled) return handled
    const code = decodeURIComponent(url.replace('/api/staff/barcodes/', ''))
    if (url.startsWith('/api/staff/barcodes/')) return products[code] ? json({ product: products[code] }) : fail('barcode.not_found', 404)
    if (url.startsWith('/api/staff/products?')) return json({ items: [{ ...bread, photo: null }] })
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function signIn(roles: string[]) {
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
}

async function mountPage(component: unknown, roles: string[] = ['cashier']) {
  const pinia = createPinia()
  setActivePinia(pinia)
  signIn(roles)
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/staff', component: empty },
      { path: '/staff/quick-sell', component: empty },
      { path: '/staff/sales', component: empty }
    ]
  })
  await router.push('/staff')
  const wrapper = mount(component as typeof QuickSellPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

function wedge(code: string) {
  for (const key of [...code, 'Enter']) window.dispatchEvent(new KeyboardEvent('keydown', { key }))
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('quick sell maths', () => {
  it.each([
    [1000, 4000, 4000],
    [1500, 12345, 18518],
    [333, 1500, 500],
    [1, 499, 0],
    [1, 500, 1],
    [2345, 1, 2]
  ])('line total of %i milli at %i rounds half-up to %i', (milli, price, total) => {
    expect(lineTotal(milli, price)).toBe(total)
  })

  it('computes change and weights', () => {
    expect(changeDue(10000, 8000)).toBe(2000)
    expect(changeDue(5000, 8000)).toBe(-3000)
    expect(changeDue(null, 8000)).toBeNull()
    expect(parseWeight('1,25')).toBe(1250)
    expect(parseWeight('0')).toBeNull()
    expect(parseWeight('abc')).toBeNull()
  })
})

describe('QuickSellPage', () => {
  it('adds a scanned product and increments it, processing queued scans in order', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    expect(wrapper.find('[data-test="cart-empty"]').exists()).toBe(true)
    const store = useQuickSellStore()
    void store.scan('1111')
    void store.scan('2222')
    void store.scan('1111')
    await flushPromises()
    const lines = wrapper.findAll('[data-test="cart-line"]')
    expect(lines).toHaveLength(2)
    expect(lines[0]?.text()).toContain('Non')
    expect(lines[0]?.text()).toContain('8 000')
    expect(lines[1]?.text()).toContain('Olma')
    expect(wrapper.find('[data-test="sale-total"]').text()).toContain('8 000')
  })

  it('listens to a USB scanner through the keyboard wedge', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    wedge('1111')
    await flushPromises()
    expect(wrapper.findAll('[data-test="cart-line"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="sale-total"]').text()).toContain('4 000')
  })

  it('shows unknown barcodes', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('9999')
    await flushPromises()
    expect(wrapper.find('[data-test="unknown-code"]').text()).toContain('9999')
  })

  it('steps a piece product by its step and removes it at the minimum', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('1111')
    await flushPromises()
    await wrapper.find('[data-test="increase"]').trigger('click')
    expect(wrapper.find('[data-test="line-total"]').text()).toContain('8 000')
    await wrapper.find('[data-test="decrease"]').trigger('click')
    await wrapper.find('[data-test="decrease"]').trigger('click')
    expect(wrapper.find('[data-test="cart-empty"]').exists()).toBe(true)
  })

  it('takes a typed weight for weighed products and totals with half-up rounding', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('2222')
    await flushPromises()
    const input = wrapper.find('[data-test="weight-input"]')
    expect(input.attributes('inputmode')).toBe('decimal')
    await input.setValue('1,5')
    expect(wrapper.find('[data-test="line-total"]').text()).toContain('18 518')
    await input.setValue('nope')
    expect((input.element as HTMLInputElement).value).toBe('1.5')
  })

  it('adds a product found by name and removes a line', async () => {
    const fetchFn = stubApi()
    const wrapper = await mountPage(QuickSellPage)
    await wrapper.find('[data-test="sale-search"]').setValue('non')
    await new Promise((resolve) => setTimeout(resolve, 300))
    await flushPromises()
    expect(fetchFn.mock.calls.map(([url]) => String(url)).filter((url) => url.includes('products'))).toEqual(['/api/staff/products?q=non&limit=20'])
    await wrapper.find('[data-test="search-result"]').trigger('click')
    expect(wrapper.findAll('[data-test="cart-line"]')).toHaveLength(1)
    await wrapper.find('[data-test="line-remove"]').trigger('click')
    expect(wrapper.find('[data-test="cart-empty"]').exists()).toBe(true)
  })

  it('defaults to cash and shows change or the shortfall', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('1111')
    await flushPromises()
    expect((wrapper.find('[data-test="pay-cash"]').element as HTMLInputElement).checked).toBe(true)
    await wrapper.find('[data-test="received-input"]').setValue('10000')
    expect(wrapper.find('[data-test="change"]').text()).toContain('6 000')
    await wrapper.find('[data-test="received-input"]').setValue('3000')
    expect(wrapper.find('[data-test="short"]').text()).toContain('1 000')
    await wrapper.find('[data-test="pay-card"]').setValue(true)
    expect(wrapper.find('[data-test="received-input"]').exists()).toBe(false)
  })

  it('keeps the client_id across a failed attempt, then shows success and resets for a new sale', async () => {
    let attempts = 0
    const fetchFn = stubApi((url, init) => {
      if (url !== '/api/staff/sales' || init?.method !== 'POST') return undefined
      attempts += 1
      return attempts === 1 ? fail('inventory.negative_not_allowed', 409) : json(sale({ total: 4000 }), 201)
    })
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('1111')
    await flushPromises()
    await wrapper.find('[data-test="complete-sale"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="sale-error"]').text()).toBe(messages.en.errors.inventory.negative_not_allowed)
    expect(wrapper.findAll('[data-test="cart-line"]')).toHaveLength(1)
    await wrapper.find('[data-test="complete-sale"]').trigger('click')
    await flushPromises()
    const bodies = fetchFn.mock.calls
      .filter(([url, init]) => url === '/api/staff/sales' && init?.method === 'POST')
      .map(([, init]) => JSON.parse(String(init?.body)) as { client_id: string; payment_method: string; lines: unknown[] })
    expect(bodies).toHaveLength(2)
    expect(bodies[0]?.client_id).toBe(bodies[1]?.client_id)
    expect(bodies[0]).toMatchObject({ payment_method: 'cash', lines: [{ product_id: 'p1', qty: '1' }] })
    expect(wrapper.find('[data-test="sale-done-number"]').text()).toContain('17')
    expect(wrapper.find('[data-test="sale-done-total"]').text()).toContain('4 000')
    await wrapper.find('[data-test="new-sale"]').trigger('click')
    expect(wrapper.find('[data-test="cart-empty"]').exists()).toBe(true)
    expect(useQuickSellStore().clientId).toBeNull()
  })

  it('disables Complete for an empty cart', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    expect(wrapper.find('[data-test="complete-sale"]').attributes('disabled')).toBeDefined()
  })
})

describe('SalesPage', () => {
  const day = (items: unknown[]) => json({ items, totals: { cash: 8000, card: 2500, count: 2 } })

  it('lists today with totals by method and hides Void from a cashier', async () => {
    stubApi((url) => (url === '/api/staff/sales' ? day([sale()]) : undefined))
    const wrapper = await mountPage(SalesPage, ['cashier'])
    expect(wrapper.find('[data-test="total-cash"]').text()).toContain('8 000')
    expect(wrapper.find('[data-test="total-card"]').text()).toContain('2 500')
    await wrapper.find('[data-test="sale-row"]').trigger('click')
    expect(wrapper.find('[data-test="sale-detail"]').text()).toContain('Non')
    expect(wrapper.find('[data-test="void-form"]').exists()).toBe(false)
  })

  it('shows empty and error states', async () => {
    stubApi((url) => (url === '/api/staff/sales' ? day([]) : undefined))
    const empty = await mountPage(SalesPage)
    expect(empty.find('[data-test="sales-empty"]').exists()).toBe(true)
    stubApi((url) => (url === '/api/staff/sales' ? fail('internal', 500) : undefined))
    const broken = await mountPage(SalesPage)
    expect(broken.find('[data-test="sales-error"]').exists()).toBe(true)
  })

  it('lets an admin void with a reason after confirming, and shows the same-day message on refusal', async () => {
    let voided = false
    let refuse = true
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/staff/sales') return day([voided ? sale({ status: 'voided', void_reason: 'Wrong item' }) : sale()])
      if (url === '/api/staff/sales/s1/void' && init?.method === 'POST') {
        if (refuse) return fail('sale.void_too_late', 409)
        voided = true
        return json(sale({ status: 'voided' }))
      }
      return undefined
    })
    const wrapper = await mountPage(SalesPage, ['admin'])
    await wrapper.find('[data-test="sale-row"]').trigger('click')
    expect(wrapper.find('[data-test="void-start"]').attributes('disabled')).toBeDefined()
    await wrapper.find('[data-test="void-reason"]').setValue('Wrong item')
    await wrapper.find('[data-test="void-form"]').trigger('submit')
    expect(wrapper.find('[data-test="void-confirm-text"]').text()).toContain('17')
    await wrapper.find('[data-test="void-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="void-error"]').text()).toBe(messages.en.errors.sale.void_too_late)
    expect(wrapper.find('[data-test="sale-status"]').text()).toContain('Completed')
    refuse = false
    await wrapper.find('[data-test="void-form"]').trigger('submit')
    await wrapper.find('[data-test="void-confirm"]').trigger('click')
    await flushPromises()
    const body = fetchFn.mock.calls.filter(([url]) => url === '/api/staff/sales/s1/void').map(([, init]) => JSON.parse(String(init?.body)) as unknown)
    expect(body.at(-1)).toEqual({ reason: 'Wrong item' })
    expect(wrapper.find('[data-test="sale-status"]').text()).toContain('Voided')
    expect(wrapper.find('[data-test="void-ok"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="void-form"]').exists()).toBe(false)
  })
})

describe('staff routes', () => {
  async function routeAs(roles: string[], path: string) {
    setActivePinia(createPinia())
    signIn(roles)
    const router = createRouter({ history: createMemoryHistory(), routes })
    installGuards(router)
    await router.push(path)
    return router.currentRoute.value.path
  }

  it.each([
    [['picker'], '/staff/quick-sell', '/forbidden'],
    [['courier'], '/staff/sales', '/forbidden'],
    [['operator'], '/staff/quick-sell', '/forbidden'],
    [['cashier'], '/staff/quick-sell', '/staff/quick-sell'],
    [['admin'], '/staff/sales', '/staff/sales'],
    [['owner'], '/staff/quick-sell', '/staff/quick-sell'],
    [['picker'], '/staff', '/staff']
  ])('%j going to %s lands on %s', async (roles, path, landing) => {
    expect(await routeAs(roles, path)).toBe(landing)
  })

  it('shows Quick sell and Sales tiles only to roles that may sell', async () => {
    const cashier = await mountPage(StaffHomePage, ['cashier'])
    expect(cashier.find('[data-test="tile-quick-sell"]').exists()).toBe(true)
    expect(cashier.find('[data-test="tile-sales"]').exists()).toBe(true)
    const picker = await mountPage(StaffHomePage, ['picker'])
    expect(picker.find('[data-test="tile-quick-sell"]').exists()).toBe(false)
    expect(picker.find('[data-test="tile-picking"]').exists()).toBe(true)
    const courier = await mountPage(StaffHomePage, ['courier'])
    expect(courier.find('[data-test="tile-courier"]').exists()).toBe(true)
    expect(courier.find('[data-test="tile-quick-sell"]').exists()).toBe(false)
  })
})

describe('F-112 review fixes', () => {
  const halfKgApples = { ...apples, id: 'p3', step: '0.500', barcodes: ['3333'] }
  const withHalfKg = (url: string) =>
    url === '/api/staff/barcodes/3333' ? json({ product: halfKgApples }) : undefined

  it('keeps a typed weight as is even when the step is 0.5 kg', async () => {
    stubApi(withHalfKg)
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('3333')
    await flushPromises()
    await wrapper.find('[data-test="weight-input"]').setValue('1.237')
    expect((wrapper.find('[data-test="weight-input"]').element as HTMLInputElement).value).toBe('1.237')
    expect(wrapper.find('[data-test="line-total"]').text()).toContain('15 271')
    expect(wrapper.find('[data-test="sale-total"]').text()).toContain('15 271')
  })

  it('focuses the weight input of a scanned weighed product and blocks Complete until a weight is typed', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    wedge('2222')
    await flushPromises()
    const input = wrapper.find('[data-test="weight-input"]')
    expect(document.activeElement).toBe(input.element)
    expect((input.element as HTMLInputElement).value).toBe('')
    expect(wrapper.find('[data-test="complete-sale"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="needs-weight"]').text()).toBe(messages.en.quickSell.needsWeight)
    await input.setValue('0,8')
    expect(wrapper.find('[data-test="complete-sale"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('[data-test="needs-weight"]').exists()).toBe(false)
  })

  it('clears the cart and client_id when cashier A signs out and B signs in', async () => {
    stubApi((url, init) => {
      if (url === '/api/staff/sales' && init?.method === 'POST') return fail('inventory.negative_not_allowed', 409)
      if (url === '/api/auth/logout') return new Response(null, { status: 204 })
      if (url === '/api/auth/login') return json({ id: 'u2', username: 'zara', roles: ['cashier'], locale: 'uz', impersonator: null })
      return undefined
    })
    const wrapper = await mountPage(QuickSellPage)
    const store = useQuickSellStore()
    await store.scan('1111')
    await wrapper.find('[data-test="complete-sale"]').trigger('click')
    await flushPromises()
    expect(store.clientId).not.toBeNull()
    useSalesStore().items = [sale() as never]
    const session = useSessionStore()
    const client = createApiClient()
    await session.logout(client)
    await session.login({ username: 'zara', password: 'secret' }, client)
    await flushPromises()
    expect(store.lines).toHaveLength(0)
    expect(store.clientId).toBeNull()
    expect(useSalesStore().items).toHaveLength(0)
    expect(wrapper.find('[data-test="cart-empty"]').exists()).toBe(true)
  })

  it('clears quick-sell state when the session is lost', async () => {
    stubApi()
    await mountPage(QuickSellPage)
    const store = useQuickSellStore()
    await store.scan('1111')
    store.clientId = 'c1'
    useSessionStore().sessionLost()
    expect(store.lines).toHaveLength(0)
    expect(store.clientId).toBeNull()
  })

  it('starts a new sale with a scan made on the success screen', async () => {
    stubApi((url, init) => (url === '/api/staff/sales' && init?.method === 'POST' ? json(sale({ total: 4000 }), 201) : undefined))
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('1111')
    await wrapper.find('[data-test="complete-sale"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="sale-done"]').exists()).toBe(true)
    wedge('1111')
    await flushPromises()
    expect(wrapper.find('[data-test="sale-done"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="cart-line"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="sale-total"]').text()).toContain('4 000')
    expect(useQuickSellStore().clientId).toBeNull()
  })

  it('looks up a barcode typed by a USB scanner into the focused search field', async () => {
    const fetchFn = stubApi()
    const wrapper = await mountPage(QuickSellPage)
    const search = wrapper.find('[data-test="sale-search"]')
    ;(search.element as HTMLInputElement).focus()
    await search.setValue('1111')
    await search.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(wrapper.findAll('[data-test="cart-line"]')).toHaveLength(1)
    expect((search.element as HTMLInputElement).value).toBe('')
    expect(fetchFn.mock.calls.some(([url]) => String(url) === '/api/staff/barcodes/1111')).toBe(true)
    await search.setValue('olma')
    await search.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect((search.element as HTMLInputElement).value).toBe('olma')
    await search.setValue('olma non')
    await search.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(fetchFn.mock.calls.filter(([url]) => String(url).startsWith('/api/staff/barcodes/'))).toHaveLength(1)
  })

  it('blurs the received field on Enter and caps it at 10 digits', async () => {
    stubApi()
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('1111')
    await flushPromises()
    const received = wrapper.find('[data-test="received-input"]')
    ;(received.element as HTMLInputElement).focus()
    await received.setValue('4780123456789')
    expect((received.element as HTMLInputElement).value).toBe('4780123456')
    expect(received.attributes('maxlength')).toBe('10')
    await received.trigger('keydown', { key: 'Enter' })
    expect(document.activeElement).not.toBe(received.element)
    expect(wrapper.findAll('[data-test="cart-line"]')).toHaveLength(1)
  })

  it('says the sale already existed when the server replays it', async () => {
    stubApi((url, init) => (url === '/api/staff/sales' && init?.method === 'POST' ? json(sale({ total: 4000 }), 200) : undefined))
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('1111')
    await wrapper.find('[data-test="complete-sale"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="sale-replay"]').text()).toBe(messages.en.quickSell.replayed)
    expect(wrapper.find('[data-test="sale-done-number"]').text()).toContain('completed')
  })

  it('shows the replay notice when the total differs, and a voided replay starts a fresh client_id', async () => {
    stubApi((url, init) => (url === '/api/staff/sales' && init?.method === 'POST' ? json(sale({ status: 'voided' }), 201) : undefined))
    const wrapper = await mountPage(QuickSellPage)
    const store = useQuickSellStore()
    await store.scan('1111')
    await wrapper.find('[data-test="complete-sale"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="sale-replay"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="sale-done-number"]').text()).toBe('Sale No. 17 was voided')
    expect(store.clientId).toBeNull()
  })

  it('shows a first-time sale without the replay notice', async () => {
    stubApi((url, init) => (url === '/api/staff/sales' && init?.method === 'POST' ? json(sale({ total: 4000 }), 201) : undefined))
    const wrapper = await mountPage(QuickSellPage)
    await useQuickSellStore().scan('1111')
    await wrapper.find('[data-test="complete-sale"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="sale-done"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="sale-replay"]').exists()).toBe(false)
  })

  it('shows a deleted cashier as a translated label', async () => {
    stubApi((url) => (url === '/api/staff/sales' ? json({ items: [sale({ cashier: null })], totals: { cash: 8000, card: 0, count: 1 } }) : undefined))
    const wrapper = await mountPage(SalesPage, ['admin'])
    expect(wrapper.find('[data-test="sale-row"]').text()).toContain(messages.en.salesDay.deletedUser)
  })

  it('has home, Quick sell and Sales links in the staff toolbar for a cashier only', async () => {
    const layoutStubs = { 'q-layout': { template: '<div><slot /></div>' }, 'q-header': { template: '<div><slot /></div>' }, 'q-toolbar': { template: '<div><slot /></div>' }, 'q-toolbar-title': { template: '<div><slot /></div>' }, 'q-page-container': { template: '<div><slot /></div>' }, ImpersonationBanner: true, LocaleSwitch: true, SignOutButton: true }
    const mountLayout = async (roles: string[]) => {
      const pinia = createPinia()
      setActivePinia(pinia)
      signIn(roles)
      const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/staff', component: { template: '<div />' } }, { path: '/staff/quick-sell', component: { template: '<div />' } }, { path: '/staff/sales', component: { template: '<div />' } }] })
      await router.push('/staff/quick-sell')
      return mount(StaffLayout, { global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs: { ...layoutStubs, 'q-icon': true } } })
    }
    const cashier = await mountLayout(['cashier'])
    expect(cashier.find('[data-test="nav-home"]').attributes('href')).toBe('/staff')
    expect(cashier.find('[data-test="nav-quick-sell"]').text()).toContain(messages.uz.staffNav.quickSell)
    expect(cashier.find('[data-test="nav-sales"]').attributes('href')).toBe('/staff/sales')
    const picker = await mountLayout(['picker'])
    expect(picker.find('[data-test="nav-home"]').exists()).toBe(true)
    expect(picker.find('[data-test="nav-sales"]').exists()).toBe(false)
  })
})
