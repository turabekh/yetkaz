// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import DeliveryZonesPage from '../src/ui/admin/delivery/DeliveryZonesPage.vue'
import CartPage from '../src/ui/customer/cart/CartPage.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import type { CartView } from '../src/core/api/cart'
import type { DeliveryApi, DeliveryQuote, DeliveryZone } from '../src/core/api/delivery'
import { amountToFree, canCheckout, emptyDraft, validateZone } from '../src/core/domain/delivery'
import { adminNav } from '../src/core/domain/adminNav'
import { useCartDeliveryStore } from '../src/core/stores/cartDelivery'
import { useCartStore } from '../src/core/stores/cart'
import { useSessionStore } from '../src/core/stores/session'

type Handler = (event: { latlng: { wrap: () => { lat: number; lng: number } } }) => void

const leafletState = vi.hoisted(() => ({
  clicks: [] as Handler[],
  circles: [] as { at: [number, number]; radius: number; className: string }[]
}))

vi.mock('../src/ui/base/map/leaflet', () => ({
  loadLeaflet: async () => {
    const map = {
      setView: () => map,
      getCenter: () => ({ wrap: () => ({ lat: 40.7, lng: 72.4 }) }),
      on: (event: string, handler: Handler) => {
        if (event === 'click') leafletState.clicks.push(handler)
        return map
      },
      remove: () => undefined
    }
    return {
      map: () => map,
      tileLayer: () => ({ addTo: () => undefined }),
      layerGroup: () => {
        leafletState.circles.length = 0
        const group = { addTo: () => group, remove: () => undefined }
        return group
      },
      circle: (at: [number, number], options: { radius: number; className: string }) => {
        leafletState.circles.push({ at, radius: options.radius, className: options.className })
        const circle = { addTo: () => circle }
        return circle
      }
    }
  }
}))

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const maps = { tile_url: 'https://tiles.test/{z}/{x}/{y}.png', attribution: 'Test', center_lat: '40.782100', center_lng: '72.344200' }
const customer = { id: 'u1', store_id: 's1', username: null, phone: '+998901234567', roles: ['customer'], locale: 'uz' }

function zone(overrides: Partial<DeliveryZone> = {}): DeliveryZone {
  return { id: 'z1', name: 'Markaz', centre_lat: '40.782100', centre_lng: '72.344200', radius_km: '3.00', fee: 8000, free_from: null, active: true, ...overrides }
}

function deliverable(overrides: Partial<Extract<DeliveryQuote, { deliverable: true }>> = {}): DeliveryQuote {
  return { deliverable: true, address_id: 'a1', subtotal: 24000, code: null, zone: { id: 'z1', name: 'Markaz' }, fee: 8000, free_from: 36000, free: false, distance_km: '0.88', total: 32000, ...overrides }
}

const outside: DeliveryQuote = { deliverable: false, address_id: 'a1', subtotal: 24000, code: 'delivery.outside_zones' }

interface Calls { url: string; method: string; body: unknown }

function stubFetch(routes: (url: string, method: string, body: unknown) => Response | null) {
  const calls: Calls[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body = init?.body ? JSON.parse(String(init.body)) : null
    calls.push({ url, method, body })
    return routes(url, method, body) ?? json({ code: 'not_found', message: 'x', fields: null }, 404)
  }))
  return calls
}

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }

async function mountWith(component: object, extraRoutes: { path: string; name: string }[]) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const blank = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', name: 'root', component }, ...extraRoutes.map((route) => ({ ...route, component: blank }))] })
  await router.push('/')
  const i18n = createI18n({ legacy: false, locale: 'uz', fallbackLocale, messages })
  return { pinia, router, i18n, mountIt: () => mount({ template: '<router-view />' }, { global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs } }) }
}

afterEach(() => {
  vi.unstubAllGlobals()
  leafletState.clicks.length = 0
  leafletState.circles.length = 0
})

describe('delivery domain', () => {
  it('validates the zone form and builds a six-place payload', () => {
    const empty = validateZone(emptyDraft())
    expect(empty.input).toBeNull()
    expect(Object.keys(empty.fields).sort()).toEqual(['centre', 'fee', 'name', 'radius_km'])
    expect(validateZone({ ...emptyDraft(), name: 'A', centre: { lat: 1, lng: 2 }, radiusKm: '51', fee: '0' }).fields).toEqual({ radius_km: 'invalid' })
    expect(validateZone({ ...emptyDraft(), name: 'A', centre: { lat: 1, lng: 2 }, radiusKm: '2', fee: '1', freeFrom: 'x' }).fields).toEqual({ free_from: 'invalid' })
    const ok = validateZone({ name: ' Markaz ', centre: { lat: 40.7821, lng: 72.3442 }, radiusKm: '2,5', fee: '8 000', freeFrom: '', active: false, yandexOnly: false })
    expect(ok.input).toEqual({ name: 'Markaz', centre_lat: '40.782100', centre_lng: '72.344200', radius_km: '2.50', fee: 8000, free_from: null, active: false, yandex_only: false })
  })

  it('shows how much is left to free delivery only below the threshold', () => {
    expect(amountToFree(deliverable())).toBe(12000)
    expect(amountToFree(deliverable({ free: true, fee: 0 }))).toBeNull()
    expect(amountToFree(deliverable({ free_from: null }))).toBeNull()
    expect(amountToFree(outside)).toBeNull()
  })

  it('registers the delivery zones page in the admin nav', () => {
    expect(adminNav.find((item) => item.name === 'admin-delivery-zones')?.to).toBe('/admin/delivery-zones')
  })
})

describe('cart delivery store', () => {
  it('ignores a stale quote that resolves after a newer one', async () => {
    setActivePinia(createPinia())
    useCartStore().$patch({ server: cartView })
    const store = useCartDeliveryStore()
    let releaseFirst: (quote: DeliveryQuote) => void = () => undefined
    const client = {
      quote: vi.fn((id: string | null) => (id === 'a1' ? new Promise<DeliveryQuote>((resolve) => { releaseFirst = resolve }) : Promise.resolve(outside)))
    } as unknown as DeliveryApi
    const first = store.refresh('a1', client)
    await store.refresh('a2', client)
    releaseFirst(deliverable())
    await first
    expect(store.outside).toBe(true)
    expect(store.deliverable).toBe(false)
  })

  it('treats delivery.no_address as the no-address state and other failures as errors', async () => {
    setActivePinia(createPinia())
    const store = useCartDeliveryStore()
    const { ApiError } = await import('../src/core/api/errors')
    await store.refresh('a1', { quote: () => Promise.reject(new ApiError('delivery.no_address', 409)) } as unknown as DeliveryApi)
    expect(store.state).toBe('no_address')
    await store.refresh('a1', { quote: () => Promise.reject(new Error('down')) } as unknown as DeliveryApi)
    expect(store.state).toBe('error')
    expect(store.deliverable).toBe(false)
  })
})

describe('admin delivery zones page', () => {
  it('lists zones, draws them, and creates a zone with a centre tapped on the map', async () => {
    let items = [zone(), zone({ id: 'z2', name: 'Shimol', fee: 12000, free_from: 50000, active: false })]
    const calls = stubFetch((url, method, body) => {
      if (url === '/api/public/maps') return json(maps)
      if (url === '/api/admin/delivery-zones' && method === 'GET') return json({ items })
      if (url === '/api/admin/delivery-zones' && method === 'POST') {
        const created = { id: 'z3', ...(body as object) } as DeliveryZone
        items = [...items, created]
        return json(created, 201)
      }
      return null
    })
    const { mountIt } = await mountWith(DeliveryZonesPage, [{ path: '/admin/settings', name: 'admin-settings' }])
    const wrapper = mountIt()
    await flushPromises()
    const rows = wrapper.findAll('[data-test="zone-row"]')
    expect(rows.map((row) => row.find('[data-test="zone-row-name"]').text())).toEqual(['Markaz', 'Shimol'])
    expect(rows[0]?.find('[data-test="zone-row-free-from"]').text()).toBe('Doʻkon sozlamasi')
    expect(rows[1]?.find('[data-test="zone-row-status"]').text()).toContain('Oʻchirilgan')
    expect(wrapper.find('[data-test="zone-settings-link"]').attributes('href')).toBe('/admin/settings')

    await wrapper.find('[data-test="zone-add"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="zone-panel"]').trigger('submit')
    expect(wrapper.find('[data-test="zone-centre-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="zone-radius-error"]').exists()).toBe(true)
    expect(calls.some((call) => call.method === 'POST')).toBe(false)
    expect(leafletState.circles.map((circle) => circle.className)).toEqual(['zone-map__zone', 'zone-map__zone'])

    leafletState.clicks[0]?.({ latlng: { wrap: () => ({ lat: 40.8, lng: 72.3 }) } })
    await wrapper.find('[data-test="zone-name"]').setValue('Janub')
    await wrapper.find('[data-test="zone-radius"]').setValue('2')
    await wrapper.find('[data-test="zone-fee"]').setValue('5000')
    await flushPromises()
    expect(wrapper.find('[data-test="zone-centre"]').text()).toContain('40.80000')
    expect(leafletState.circles.find((circle) => circle.className === 'zone-map__editing')).toEqual({ at: [40.8, 72.3], radius: 2000, className: 'zone-map__editing' })
    await wrapper.find('[data-test="zone-panel"]').trigger('submit')
    await flushPromises()
    expect(calls.find((call) => call.method === 'POST')?.body).toEqual({ name: 'Janub', centre_lat: '40.800000', centre_lng: '72.300000', radius_km: '2.00', fee: 5000, free_from: null, active: true, yandex_only: false })
    expect(wrapper.find('[data-test="zone-panel"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="zone-row-name"]').map((cell) => cell.text())).toEqual(['Janub', 'Markaz', 'Shimol'])
  })

  it('keeps the panel open with the server error and deletes after confirm', async () => {
    const calls = stubFetch((url, method) => {
      if (url === '/api/public/maps') return json(maps)
      if (url === '/api/admin/delivery-zones' && method === 'GET') return json({ items: [zone()] })
      if (url === '/api/admin/delivery-zones/z1' && method === 'PATCH') return json({ code: 'delivery.zone_name_taken', message: 'x', fields: null }, 409)
      if (url === '/api/admin/delivery-zones/z1' && method === 'DELETE') return new Response(null, { status: 204 })
      return null
    })
    const { mountIt } = await mountWith(DeliveryZonesPage, [{ path: '/admin/settings', name: 'admin-settings' }])
    const wrapper = mountIt()
    await flushPromises()
    await wrapper.find('[data-test="zone-edit"]').trigger('click')
    await flushPromises()
    expect(leafletState.circles).toEqual([{ at: [40.7821, 72.3442], radius: 3000, className: 'zone-map__editing' }])
    await wrapper.find('[data-test="zone-panel"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="zone-action-error"]').text()).toBe('Bu nomli hudud allaqachon bor.')
    expect(wrapper.find('[data-test="zone-panel"]').exists()).toBe(true)
    await wrapper.find('[data-test="zone-cancel"]').trigger('click')
    await wrapper.find('[data-test="zone-delete"]').trigger('click')
    expect(calls.some((call) => call.method === 'DELETE')).toBe(false)
    await wrapper.find('[data-test="zone-submit"]').trigger('submit')
    await wrapper.find('[data-test="zone-panel"]').trigger('submit')
    await flushPromises()
    expect(calls.filter((call) => call.method === 'DELETE')).toHaveLength(1)
    expect(wrapper.find('[data-test="zone-empty"]').exists()).toBe(true)
  })

  it('shows the list error state', async () => {
    stubFetch((url) => (url === '/api/admin/delivery-zones' ? json({ code: 'x', message: 'x', fields: null }, 500) : null))
    const { mountIt } = await mountWith(DeliveryZonesPage, [{ path: '/admin/settings', name: 'admin-settings' }])
    const wrapper = mountIt()
    await flushPromises()
    expect(wrapper.find('[data-test="zone-error"]').exists()).toBe(true)
  })
})

const cartRoutes = [
  { path: '/home', name: 'customer-home' },
  { path: '/a', name: 'customer-addresses' },
  { path: '/a/new', name: 'customer-address-new' }
]

const cartView: CartView = { lines: [{ product_id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, qty: '2.000', line_total: 24000, availability: 'in', photo: null, flag: null }], count: 1, subtotal: 24000, unavailable_count: 0 }
const homeAddress = { id: 'a1', label: 'home', lat: '40.78', lng: '72.34', landmark: 'Bozor', street: null, house: null, phone: '+998901234567', is_default: true }

async function mountCart(quote: () => Response, addresses: unknown[] = [homeAddress]) {
  const calls = stubFetch((url) => {
    if (url === '/api/auth/me') return json(customer)
    if (url === '/api/me/addresses') return json({ items: addresses })
    if (url.startsWith('/api/cart/delivery')) return quote()
    return null
  })
  const { mountIt } = await mountWith(CartPage, cartRoutes)
  await useSessionStore().ensureLoaded()
  useCartStore().$patch({ owner: 'user:u1', enabled: true, state: 'ready', server: cartView })
  const wrapper = mountIt()
  await flushPromises()
  return { wrapper, calls }
}

describe('cart delivery block', () => {
  it('shows the fee, the free-delivery hint and total = subtotal + fee, checkout enabled', async () => {
    const { wrapper, calls } = await mountCart(() => json(deliverable()))
    expect(calls.some((call) => call.url === '/api/cart/delivery?address_id=a1')).toBe(true)
    expect(wrapper.find('[data-test="delivery-fee"]').text()).toContain('8 000')
    expect(wrapper.find('[data-test="delivery-to-free"]').text()).toBe('Yana 12 000 soʻm qoʻshsangiz bepul')
    expect(wrapper.find('[data-test="cart-total"]').text()).toContain('32 000')
    expect(wrapper.find('[data-test="checkout"]').attributes('disabled')).toBeUndefined()
  })

  it('shows Bepul when delivery is free', async () => {
    const { wrapper } = await mountCart(() => json(deliverable({ fee: 0, free: true, total: 24000 })))
    expect(wrapper.find('[data-test="delivery-free"]').text()).toContain('Bepul')
    expect(wrapper.find('[data-test="delivery-to-free"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="cart-total"]').text()).toContain('24 000')
  })

  it('outside every zone shows the message with a change-address link and no total; checkout stays disabled', async () => {
    const { wrapper } = await mountCart(() => json(outside))
    expect(wrapper.find('[data-test="delivery-outside"]').text()).toContain('Bu manzilga hozircha yetkazib bera olmaymiz.')
    expect(wrapper.find('[data-test="delivery-change-address"]').attributes('href')).toBe('/a')
    expect(wrapper.find('[data-test="cart-total"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="checkout"]').attributes('data-step')).toBe('zone')
    expect(wrapper.find('[data-test="checkout"]').text()).toContain('Manzilni oʻzgartirish')
    expect(wrapper.find('[data-test="cart-step-hint"]').text()).toContain('Boshqa manzil tanlang')
    expect(useCartDeliveryStore().deliverable).toBe(false)
  })

  it('with no saved address links to adding one and does not ask for a quote', async () => {
    const { wrapper, calls } = await mountCart(() => json(deliverable()), [])
    expect(wrapper.find('[data-test="delivery-add-address"]').attributes('href')).toBe('/a/new')
    expect(wrapper.find('[data-test="cart-step-hint"]').text()).toContain('Manzilingizni qoʻshing')
    const button = wrapper.find('[data-test="checkout"]')
    expect(button.text()).toContain('Manzil qoʻshish')
    expect(button.attributes('disabled')).toBeUndefined()
    await button.trigger('click')
    await flushPromises()
    expect(wrapper.vm.$router.currentRoute.value.fullPath).toBe('/a/new?next=cart')
    expect(calls.some((call) => call.url.startsWith('/api/cart/delivery'))).toBe(false)
  })

  it('shows an error when the quote request fails', async () => {
    const { wrapper } = await mountCart(() => json({ code: 'x', message: 'x', fields: null }, 500))
    expect(wrapper.find('[data-test="delivery-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="cart-total"]').exists()).toBe(false)
  })

  it('asks for a new quote when the subtotal changes', async () => {
    const { calls } = await mountCart(() => json(deliverable()))
    const before = calls.filter((call) => call.url.startsWith('/api/cart/delivery')).length
    useCartStore().server = { ...cartView, subtotal: 48000, lines: cartView.lines.map((item) => ({ ...item, qty: '4.000', line_total: 48000 })) }
    await flushPromises()
    expect(calls.filter((call) => call.url.startsWith('/api/cart/delivery')).length).toBe(before + 1)
  })
})

describe('checkout rule', () => {
  it('allows checkout only with a ready cart, a deliverable quote and checkout open', () => {
    const cases: [boolean, { deliverable: boolean }, boolean, boolean][] = [
      [true, { deliverable: true }, true, true],
      [true, { deliverable: false }, true, false],
      [false, { deliverable: true }, true, false],
      [true, { deliverable: true }, false, false]
    ]
    for (const [ready, delivery, open, expected] of cases) expect(canCheckout(ready, delivery, open)).toBe(expected)
  })

  it('opens checkout for a ready, deliverable cart', () => {
    expect(canCheckout(true, { deliverable: true }, true)).toBe(true)
  })

  it('is false while the quote is loading, outside zones or without an address', () => {
    setActivePinia(createPinia())
    const store = useCartDeliveryStore()
    for (const state of ['loading', 'no_address', 'error', 'idle'] as const) {
      store.$patch({ state, quote: deliverable() })
      expect(canCheckout(true, store, true)).toBe(false)
    }
    store.$patch({ state: 'ready', quote: outside })
    expect(canCheckout(true, store, true)).toBe(false)
    store.$patch({ state: 'ready', quote: deliverable() })
    expect(canCheckout(true, store, true)).toBe(true)
  })
})

describe('cart delivery quote after a cart write', () => {
  it('waits for the write to land and asks once with the new subtotal, then shows free delivery', async () => {
    const bigger: CartView = { ...cartView, subtotal: 48000, lines: cartView.lines.map((item) => ({ ...item, qty: '4.000', line_total: 48000 })) }
    let releaseWrite: () => void = () => undefined
    const calls = stubFetch((url, method) => {
      if (url === '/api/auth/me') return json(customer)
      if (url === '/api/me/addresses') return json({ items: [homeAddress] })
      if (url.startsWith('/api/cart/delivery')) return null
      return method === 'GET' ? json(cartView) : null
    })
    const fetchMock = vi.mocked(fetch)
    const base = fetchMock.getMockImplementation()
    let serverSubtotal = 24000
    fetchMock.mockImplementation(async (input, init) => {
      const url = String(input)
      if (url.startsWith('/api/cart/delivery')) {
        calls.push({ url, method: 'GET', body: { subtotal: serverSubtotal } })
        return serverSubtotal >= 36000 ? json(deliverable({ subtotal: serverSubtotal, fee: 0, free: true, total: serverSubtotal })) : json(deliverable())
      }
      if (url.startsWith('/api/cart') && init?.method && init.method !== 'GET') {
        calls.push({ url, method: init.method, body: null })
        await new Promise<void>((resolve) => { releaseWrite = resolve })
        serverSubtotal = 48000
        return json(bigger)
      }
      return base ? base(input, init) : json({}, 404)
    })
    const { mountIt } = await mountWith(CartPage, cartRoutes)
    await useSessionStore().ensureLoaded()
    const cart = useCartStore()
    cart.$patch({ owner: 'user:u1', enabled: true, state: 'ready', server: cartView })
    const wrapper = mountIt()
    await flushPromises()
    const quotes = () => calls.filter((call) => call.url.startsWith('/api/cart/delivery'))
    expect(quotes()).toHaveLength(1)
    const write = cart.setQty(homeLine(), '4')
    await flushPromises()
    expect(quotes()).toHaveLength(1)
    releaseWrite()
    await write
    await flushPromises()
    expect(quotes()).toHaveLength(2)
    expect(quotes().at(1)?.body).toEqual({ subtotal: 48000 })
    expect(wrapper.find('[data-test="delivery-free"]').text()).toContain('Bepul')
    expect(wrapper.find('[data-test="cart-total"]').text()).toContain('48 000')
  })
})

function homeLine() {
  const [line] = cartView.lines
  if (!line) throw new Error('no line')
  return line
}

describe('admin zone form keyboard path', () => {
  it('sets the centre from the map centre or typed coordinates, labels row actions by zone and shows Bepul for 0', async () => {
    stubFetch((url, method) => {
      if (url === '/api/public/maps') return json(maps)
      if (url === '/api/admin/delivery-zones' && method === 'GET') return json({ items: [zone({ free_from: 0 })] })
      return null
    })
    const { mountIt } = await mountWith(DeliveryZonesPage, [{ path: '/admin/settings', name: 'admin-settings' }])
    const wrapper = mountIt()
    await flushPromises()
    expect(wrapper.find('[data-test="zone-row-free-from"]').text()).toBe('Bepul')
    expect(wrapper.find('[data-test="zone-edit"]').attributes('aria-label')).toContain('Markaz')
    expect(wrapper.find('[data-test="zone-delete"]').attributes('aria-label')).toContain('Markaz')
    await wrapper.find('[data-test="zone-add"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="zone-centre-at-map"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="zone-centre"]').text()).toContain('40.70000')
    await wrapper.find('[data-test="zone-lat"]').setValue('40.9')
    await flushPromises()
    expect(wrapper.find('[data-test="zone-centre"]').text()).toContain('40.90000, 72.40000')
    expect(wrapper.find('[data-test="zone-map"]').attributes('role')).toBe('application')
  })
})
