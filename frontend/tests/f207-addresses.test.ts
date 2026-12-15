// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import HomePage from '../src/ui/customer/HomePage.vue'
import AddressesPage from '../src/ui/customer/address/AddressesPage.vue'
import AddressFormPage from '../src/ui/customer/address/AddressFormPage.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import type { Address } from '../src/core/api/addresses'
import { locate, toInput, validateAddress, type AddressDraft } from '../src/core/domain/address'
import { useSessionStore } from '../src/core/stores/session'
import { useAddressesStore } from '../src/core/stores/addresses'
import { routes } from '../src/router/routes'
import { fakeWebApp } from './telegramFake'

interface LatLngLike {
  lat: number
  lng: number
  wrap: () => { lat: number; lng: number }
}

function latlng(lat: number, lng: number): LatLngLike {
  return { lat, lng, wrap: () => ({ lat, lng: ((((lng + 180) % 360) + 360) % 360) - 180 }) }
}

const leafletState = vi.hoisted(() => ({
  clicks: [] as ((event: { latlng: LatLngLike }) => void)[],
  removed: 0,
  gate: null as Promise<void> | null,
  centre: [40.7821, 72.3442] as [number, number],
  views: [] as [number, number][],
  tiles: [] as { url: string; attribution: string }[],
  markers: [] as { at: [number, number] }[]
}))

vi.mock('../src/ui/base/map/leaflet', () => ({
  loadLeaflet: async () => {
    if (leafletState.gate) await leafletState.gate
    const map = {
      setView: (at: [number, number]) => {
        leafletState.views.push(at)
        return map
      },
      getCenter: () => ({ wrap: () => ({ lat: leafletState.centre[0], lng: leafletState.centre[1] }) }),
      on: (event: string, handler: (event: { latlng: LatLngLike }) => void) => {
        if (event === 'click') leafletState.clicks.push(handler)
        return map
      },
      remove: () => {
        leafletState.removed += 1
      }
    }
    return {
      map: () => map,
      tileLayer: (url: string, options: { attribution: string }) => {
        leafletState.tiles.push({ url, attribution: options.attribution })
        return { addTo: () => undefined }
      },
      divIcon: () => ({}),
      marker: (at: [number, number]) => {
        const marker = { at }
        leafletState.markers.push(marker)
        const handle = {
          addTo: () => handle,
          on: () => handle,
          setLatLng: (next: [number, number]) => {
            marker.at = next
          },
          getLatLng: () => ({ lat: marker.at[0], lng: marker.at[1] })
        }
        return handle
      }
    }
  }
}))

function json(body: unknown, status = 200): Response {
  return new Response(body === null ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const customer = { id: 'u1', store_id: 's1', username: null, phone: '+998901234567', roles: ['customer'], locale: 'uz' }
const staff = { id: 'u9', store_id: 's1', username: 'sam', phone: null, roles: ['admin'], locale: 'uz' }
const maps = { tile_url: 'https://tiles.test/{z}/{x}/{y}.png', attribution: '© Test', center_lat: '40.782100', center_lng: '72.344200' }

function address(overrides: Partial<Address> = {}): Address {
  return { id: 'a1', label: null, lat: '40.780000', lng: '72.340000', landmark: 'Eski bozor yonida', street: null, house: null, phone: '+998901234567', is_default: true, ...overrides }
}

interface Backend {
  me: unknown
  items: Address[]
  calls: { url: string; method: string; body: unknown }[]
  fail: Record<string, string>
  hold: Record<string, Promise<void>>
  maps: typeof maps
}

function backend(me: unknown, items: Address[] = []): Backend {
  const state: Backend = { me, items, calls: [], fail: {}, hold: {}, maps: { ...maps } }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    state.calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : null })
    const held = state.hold[`${method} ${url}`]
    if (held) await held
    const failure = state.fail[`${method} ${url}`]
    if (failure) return json({ code: failure, message: 'x', fields: null }, 422)
    if (url === '/api/auth/me') return state.me ? json(state.me) : json({ code: 'auth.not_signed_in', message: 'x', fields: null }, 401)
    if (url === '/api/public/maps') return json(state.maps)
    if (url === '/api/catalog/home') return json({ store: { name: 'Ali market' }, categories: [] })
    if (url === '/api/cart') return json({ lines: [], count: 0, subtotal: 0, unavailable_count: 0 })
    if (url === '/api/me/addresses' && method === 'GET') return json({ items: state.items })
    if (url === '/api/me/addresses' && method === 'POST') {
      const created = address({ id: `a${state.items.length + 1}`, ...(state.calls.at(-1)?.body as object), is_default: state.items.length === 0 })
      state.items = [...state.items, created]
      return json(created, 201)
    }
    const match = /^\/api\/me\/addresses\/([^/]+)(\/default)?$/.exec(url)
    if (match) {
      const id = match[1]
      if (match[2]) {
        state.items = state.items.map((item) => ({ ...item, is_default: item.id === id }))
        return json(state.items.find((item) => item.id === id))
      }
      if (method === 'DELETE') {
        state.items = state.items.filter((item) => item.id !== id)
        if (state.items.length && !state.items.some((item) => item.is_default)) state.items = state.items.map((item, index) => (index === 0 ? { ...item, is_default: true } : item))
        return new Response(null, { status: 204 })
      }
      if (method === 'PATCH') {
        state.items = state.items.map((item) => (item.id === id ? { ...item, ...(state.calls.at(-1)?.body as object) } : item))
        return json(state.items.find((item) => item.id === id))
      }
    }
    return json({ code: 'not_found', message: 'x', fields: null }, 404)
  }))
  return state
}

async function mountAt(path: string, locale = 'uz') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: HomePage },
      { path: '/account/addresses', name: 'customer-addresses', component: AddressesPage },
      { path: '/account/addresses/new', name: 'customer-address-new', component: AddressFormPage },
      { path: '/account/addresses/:id', name: 'customer-address-edit', component: AddressFormPage },
      { path: '/account/sign-in', name: 'customer-sign-in', component: { template: '<div />' } },
      { path: '/search', name: 'customer-search', component: { template: '<div />' } },
      { path: '/account', name: 'customer-account', component: { template: '<div />' } }
    ]
  })
  await useSessionStore().ensureLoaded()
  await router.push(path)
  const i18n = createI18n({ legacy: false, locale, fallbackLocale, messages })
  const wrapper = mount({ template: '<router-view />' }, {
    global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } } }
  })
  await flushPromises()
  return { wrapper, router, i18n }
}

function draft(overrides: Partial<AddressDraft> = {}): AddressDraft {
  return { pin: { lat: 40.78, lng: 72.34 }, landmark: 'Eski bozor', phone: '90 123 45 67', street: '', house: '', label: null, ...overrides }
}

beforeEach(() => {
  localStorage.clear()
  leafletState.clicks.length = 0
  leafletState.views.length = 0
  leafletState.tiles.length = 0
  leafletState.markers.length = 0
  leafletState.removed = 0
  leafletState.gate = null
  leafletState.centre = [40.7821, 72.3442]
})
afterEach(() => {
  vi.unstubAllGlobals()
  delete (window as { Telegram?: unknown }).Telegram
})

describe('address domain', () => {
  it('requires a pin, a 2..200 landmark and a complete phone', () => {
    expect(validateAddress(draft())).toEqual({})
    expect(validateAddress(draft({ pin: null, landmark: ' a ', phone: '90 12' }))).toEqual({ pin: 'address.pin_required', landmark: 'address.landmark_invalid', phone: 'account.phone_invalid' })
    expect(validateAddress(draft({ landmark: 'x'.repeat(201) })).landmark).toBe('address.landmark_invalid')
  })

  it('builds the payload with six-place pins, canonical phone and the label key', () => {
    const input = toInput(draft({ label: 'work', street: '  Navoiy  ', landmark: ' Eski   bozor ' }))
    expect(input).toEqual({ lat: '40.780000', lng: '72.340000', landmark: 'Eski bozor', phone: '+998901234567', label: 'work', street: 'Navoiy', house: null })
  })

  it('maps geolocation success, denial and absence', async () => {
    const ok = { getCurrentPosition: (success: (p: { coords: { latitude: number; longitude: number } }) => void) => success({ coords: { latitude: 40.1, longitude: 72.2 } }) }
    await expect(locate(ok)).resolves.toEqual({ lat: 40.1, lng: 72.2 })
    const denied = { getCurrentPosition: (_: unknown, failure: (e: { code: number }) => void) => failure({ code: 1 }) }
    await expect(locate(denied)).rejects.toThrow('address.geo_denied')
    await expect(locate(null)).rejects.toThrow('address.geo_unavailable')
  })

  it('routes the address pages to the account area so signed-out users go to sign-in', () => {
    const children = routes[0]?.children ?? []
    for (const name of ['customer-addresses', 'customer-address-new', 'customer-address-edit']) {
      expect(children.find((route) => route.name === name)?.meta?.area).toBe('account')
    }
  })
})

describe('address form', () => {
  it('shows validation errors and sends nothing without a pin and landmark', async () => {
    const api = backend(customer)
    const { wrapper } = await mountAt('/account/addresses/new')
    expect((wrapper.find('[data-test="phone"]').element as HTMLInputElement).value).toBe('90 123 45 67')
    await wrapper.find('[data-test="address-form"]').trigger('submit')
    expect(wrapper.find('[data-test="pin-error"]').text()).toBe('Xaritada nuqtani belgilang.')
    expect(wrapper.find('[data-test="landmark-error"]').text()).toBe('Moʻljalni yozing (2–200 belgi).')
    expect(api.calls.some((call) => call.method === 'POST')).toBe(false)
  })

  it('uses tiles from the maps config, centres on the store and a map tap sets the pin', async () => {
    const api = backend(customer)
    const { wrapper, router } = await mountAt('/account/addresses/new')
    expect(wrapper.find('[data-test="map"]').attributes('aria-label')).toBe('Xarita: yetkazish nuqtasini bosing')
    expect(leafletState.tiles).toEqual([{ url: maps.tile_url, attribution: '© Test' }])
    expect(leafletState.views[0]).toEqual([40.7821, 72.3442])
    expect(wrapper.find('[data-test="pin-state"]').text()).toBe('Nuqta hali belgilanmagan')
    leafletState.clicks[0]?.({ latlng: latlng(40.79, 72.35) })
    await flushPromises()
    expect(wrapper.find('[data-test="pin-state"]').text()).toBe('Nuqta belgilandi: 40.79000, 72.35000')
    await wrapper.find('[data-test="landmark"]').setValue('Koʻk darvoza')
    await wrapper.find('[data-test="label-work"]').trigger('click')
    await wrapper.find('[data-test="address-form"]').trigger('submit')
    await flushPromises()
    const post = api.calls.find((call) => call.method === 'POST')
    expect(post?.body).toEqual({ lat: '40.790000', lng: '72.350000', landmark: 'Koʻk darvoza', phone: '+998901234567', label: 'work', street: null, house: null })
    expect(router.currentRoute.value.name).toBe('customer-addresses')
  })

  it('sets the pin from geolocation and translates a denial', async () => {
    backend(customer)
    let allow = true
    vi.stubGlobal('navigator', { ...navigator, geolocation: { getCurrentPosition: (ok: (p: unknown) => void, fail: (e: unknown) => void) => (allow ? ok({ coords: { latitude: 40.8, longitude: 72.3 } }) : fail({ code: 1 })) } })
    const { wrapper } = await mountAt('/account/addresses/new', 'ru')
    await wrapper.find('[data-test="locate"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="pin-state"]').text()).toBe('Точка отмечена: 40.80000, 72.30000')
    expect(leafletState.markers[0]?.at).toEqual([40.8, 72.3])
    allow = false
    await wrapper.find('[data-test="locate"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="geo-error"]').text()).toBe('Доступ к местоположению запрещён. Отметьте точку на карте.')
  })

  it('edits a saved address centred on its pin and shows a translated server error', async () => {
    const api = backend(customer, [address({ label: 'home', street: 'Navoiy' })])
    api.fail['PATCH /api/me/addresses/a1'] = 'address.limit'
    const { wrapper, router } = await mountAt('/account/addresses/a1')
    expect(leafletState.views[0]).toEqual([40.78, 72.34])
    expect((wrapper.find('[data-test="landmark"]').element as HTMLTextAreaElement).value).toBe('Eski bozor yonida')
    expect(wrapper.find('[data-test="label-home"]').attributes('aria-pressed')).toBe('true')
    await wrapper.find('[data-test="address-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="address-error"]').text()).toBe('Koʻpi bilan 10 ta manzil saqlash mumkin.')
    expect(router.currentRoute.value.name).toBe('customer-address-edit')
  })

  it('uses the Telegram MainButton "Saqlash" inside the Mini App and releases it on leave', async () => {
    backend(customer)
    const main = { setText: vi.fn(), enable: vi.fn(), disable: vi.fn(), onClick: vi.fn(), offClick: vi.fn(), show: vi.fn(), hide: vi.fn() }
    fakeWebApp({ MainButton: main })
    const { wrapper, router } = await mountAt('/account/addresses/new')
    expect(main.setText).toHaveBeenCalledWith('Saqlash')
    expect(wrapper.find('[data-test="address-save"]').exists()).toBe(false)
    await router.push('/account/addresses')
    await flushPromises()
    expect(main.hide).toHaveBeenCalled()
  })
})

describe('address list', () => {
  it('lists default first, switches default and deletes after confirm', async () => {
    const api = backend(customer, [address({ id: 'a2', landmark: 'Ish joyi', is_default: false }), address()])
    const { wrapper } = await mountAt('/account/addresses')
    const landmarks = () => wrapper.findAll('[data-test="address-landmark"]').map((node) => node.text())
    expect(landmarks()).toEqual(['Eski bozor yonida', 'Ish joyi'])
    expect(wrapper.findAll('[data-test="address-item"]')[0]?.find('[data-test="address-default"]').text()).toBe('Asosiy')
    await wrapper.find('[data-test="address-make-default"]').trigger('click')
    await flushPromises()
    expect(landmarks()).toEqual(['Ish joyi', 'Eski bozor yonida'])
    expect(wrapper.find('[data-test="addresses-notice"]').text()).toBe('Asosiy manzil oʻzgardi.')
    await wrapper.findAll('[data-test="address-remove"]')[0]?.trigger('click')
    expect(wrapper.find('[data-test="address-confirm"]').text()).toContain('Bu manzil oʻchirilsinmi?')
    await wrapper.find('[data-test="address-remove-no"]').trigger('click')
    expect(api.calls.some((call) => call.method === 'DELETE')).toBe(false)
    await wrapper.findAll('[data-test="address-remove"]')[0]?.trigger('click')
    await wrapper.find('[data-test="address-remove-yes"]').trigger('click')
    await flushPromises()
    expect(api.calls.filter((call) => call.method === 'DELETE').map((call) => call.url)).toEqual(['/api/me/addresses/a2'])
    expect(landmarks()).toEqual(['Eski bozor yonida'])
    expect(wrapper.find('[data-test="address-default"]').exists()).toBe(true)
  })

  it('keeps the old default when switching fails and shows the error', async () => {
    const api = backend(customer, [address(), address({ id: 'a2', landmark: 'Ish joyi', is_default: false })])
    api.fail['POST /api/me/addresses/a2/default'] = 'address.not_found'
    const { wrapper } = await mountAt('/account/addresses')
    await wrapper.find('[data-test="address-make-default"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="addresses-error"]').text()).toBe('Manzil topilmadi.')
    expect(wrapper.findAll('[data-test="address-landmark"]')[0]?.text()).toBe('Eski bozor yonida')
  })

  it('shows empty and error states', async () => {
    const api = backend(customer)
    const empty = await mountAt('/account/addresses')
    expect(empty.wrapper.find('[data-test="addresses-empty"]').exists()).toBe(true)
    api.fail['GET /api/me/addresses'] = 'unknown'
    const failed = await mountAt('/account/addresses')
    expect(failed.wrapper.find('[data-test="addresses-load-error"]').text()).toContain('Manzillarni yuklab boʻlmadi.')
  })
})

describe('home address line', () => {
  it('shows the default landmark and links to the list', async () => {
    backend(customer, [address()])
    const { wrapper } = await mountAt('/')
    expect(wrapper.find('[data-test="address-text"]').text()).toBe('Eski bozor yonida')
    expect(wrapper.find('[data-test="address-link"]').attributes('href')).toBe('/account/addresses')
  })

  it('links to a new address when none is saved', async () => {
    backend(customer)
    const { wrapper } = await mountAt('/')
    expect(wrapper.find('[data-test="address-text"]').text()).toBe('Manzil qoʻshing')
    expect(wrapper.find('[data-test="address-link"]').attributes('href')).toBe('/account/addresses/new')
  })

  it('never calls the address API for a staff or signed-out session', async () => {
    const staffApi = backend(staff)
    await mountAt('/')
    expect(staffApi.calls.some((call) => call.url.startsWith('/api/me/addresses'))).toBe(false)
    const anonymous = backend(null)
    const { wrapper } = await mountAt('/')
    expect(anonymous.calls.some((call) => call.url.startsWith('/api/me/addresses'))).toBe(false)
    expect(wrapper.find('[data-test="address-link"]').attributes('href')).toBe('/account/addresses/new')
  })

  it('drops the previous customer addresses when the session changes', async () => {
    backend(customer, [address()])
    await mountAt('/')
    const store = useAddressesStore()
    expect(store.items).toHaveLength(1)
    store.resetForSession()
    expect(store.items).toHaveLength(0)
  })
})

function deferred() {
  let resolve: () => void = () => undefined
  const promise = new Promise<void>((done) => {
    resolve = done
  })
  return { promise, resolve }
}

describe('address review fixes', () => {
  it('keeps the label key when the language changes between saving and editing', async () => {
    const api = backend(customer)
    const { wrapper, router, i18n } = await mountAt('/account/addresses/new')
    leafletState.clicks[0]?.({ latlng: latlng(40.79, 72.35) })
    await wrapper.find('[data-test="landmark"]').setValue('Koʻk darvoza')
    await wrapper.find('[data-test="label-home"]').trigger('click')
    await wrapper.find('[data-test="address-form"]').trigger('submit')
    await flushPromises()
    expect(api.calls.find((call) => call.method === 'POST')?.body).toMatchObject({ label: 'home' })
    i18n.global.locale.value = 'ru'
    await flushPromises()
    expect(wrapper.find('[data-test="address-label"]').text()).toBe('Дом')
    await router.push('/account/addresses/a1')
    await flushPromises()
    expect(wrapper.find('[data-test="label-home"]').attributes('aria-pressed')).toBe('true')
    expect(wrapper.find('[data-test="label-home"]').text()).toBe('Дом')
    await wrapper.find('[data-test="address-form"]').trigger('submit')
    await flushPromises()
    expect(api.calls.find((call) => call.method === 'PATCH')?.body).toMatchObject({ label: 'home' })
  })

  it('passes the attribution to Leaflet as escaped plain text', async () => {
    const api = backend(customer)
    api.maps.attribution = '<img src=x onerror=alert(1)> & Co'
    await mountAt('/account/addresses/new')
    expect(leafletState.tiles[0]?.attribution).toBe('&lt;img src=x onerror=alert(1)&gt; &amp; Co')
  })

  it('centres on the saved pin when the address arrives after the map was built', async () => {
    const api = backend(customer, [address()])
    const gate = deferred()
    api.hold['GET /api/me/addresses'] = gate.promise
    const { wrapper } = await mountAt('/account/addresses/a1')
    expect(leafletState.views).toEqual([[40.7821, 72.3442]])
    gate.resolve()
    await flushPromises()
    expect(leafletState.views.at(-1)).toEqual([40.78, 72.34])
    expect(wrapper.find('[data-test="pin-state"]').text()).toBe('Nuqta belgilandi: 40.78000, 72.34000')
    const views = leafletState.views.length
    leafletState.clicks[0]?.({ latlng: latlng(40.79, 432.35) })
    await flushPromises()
    expect(leafletState.views).toHaveLength(views)
    expect(wrapper.find('[data-test="pin-state"]').text()).toBe('Nuqta belgilandi: 40.79000, 72.35000')
  })

  it('sets the pin at the map centre from a button and announces it politely', async () => {
    backend(customer)
    leafletState.centre = [40.8, 72.31]
    const { wrapper } = await mountAt('/account/addresses/new')
    const button = wrapper.find('[data-test="pin-centre"]')
    expect(button.attributes('aria-label')).toBe('Pinni xarita markaziga qoʻyish')
    expect(button.attributes('type')).toBe('button')
    expect(button.text()).toBe('')
    await button.trigger('click')
    await flushPromises()
    const state = wrapper.find('[data-test="pin-state"]')
    expect(state.attributes('aria-live')).toBe('polite')
    expect(state.text()).toBe('Nuqta belgilandi: 40.80000, 72.31000')
  })

  it('shows the two map actions as labelled icon buttons over the map and keeps the pin line under it', async () => {
    backend(customer)
    const { wrapper } = await mountAt('/account/addresses/new')
    const frame = wrapper.get('.map-picker__frame')
    expect(frame.find('[data-test="map"]').exists()).toBe(true)
    const tools = frame.findAll('button')
    expect(tools.map((tool) => tool.attributes('data-test'))).toEqual(['pin-centre', 'locate'])
    expect(tools.map((tool) => tool.attributes('aria-label'))).toEqual(['Pinni xarita markaziga qoʻyish', 'Mening joylashuvim'])
    expect(tools.map((tool) => tool.attributes('type'))).toEqual(['button', 'button'])
    expect(tools.map((tool) => tool.text())).toEqual(['', ''])
    expect(frame.find('[data-test="pin-state"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pin-state"]').text()).toBe('Nuqta hali belgilanmagan')
  })

  it('disables the centre button until the map is ready and the location button while locating', async () => {
    backend(customer)
    const gate = deferred()
    leafletState.gate = gate.promise
    const pending: { answer: ((position: unknown) => void) | null } = { answer: null }
    vi.stubGlobal('navigator', { ...navigator, geolocation: { getCurrentPosition: (ok: (position: unknown) => void) => { pending.answer = ok } } })
    const { wrapper } = await mountAt('/account/addresses/new')
    expect(wrapper.get('[data-test="pin-centre"]').attributes('disabled')).toBeDefined()
    gate.resolve()
    await flushPromises()
    expect(wrapper.get('[data-test="pin-centre"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-test="locate"]').trigger('click')
    const locate = wrapper.get('[data-test="locate"]')
    expect(locate.attributes('disabled')).toBeDefined()
    expect(locate.attributes('aria-label')).toBe('Joylashuv aniqlanmoqda…')
    expect(wrapper.get('[data-test="locating"]').text()).toBe('Joylashuv aniqlanmoqda…')
    pending.answer?.({ coords: { latitude: 40.8, longitude: 72.3 } })
    await flushPromises()
    expect(wrapper.get('[data-test="locate"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('[data-test="locating"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pin-state"]').text()).toBe('Nuqta belgilandi: 40.80000, 72.30000')
  })

  it('puts street and house on one row and still saves both', async () => {
    const api = backend(customer)
    const { wrapper } = await mountAt('/account/addresses/new')
    const row = wrapper.get('[data-test="street-house-row"]')
    expect(row.findAll('input').map((input) => input.attributes('data-test'))).toEqual(['street', 'house'])
    leafletState.clicks[0]?.({ latlng: latlng(40.79, 72.35) })
    await wrapper.find('[data-test="landmark"]').setValue('Koʻk darvoza')
    await row.get('[data-test="street"]').setValue('Navoiy')
    await row.get('[data-test="house"]').setValue('12')
    await wrapper.find('[data-test="address-form"]').trigger('submit')
    await flushPromises()
    expect(api.calls.find((call) => call.method === 'POST')?.body).toMatchObject({ street: 'Navoiy', house: '12' })
  })

  it('removes the map on unmount', async () => {
    backend(customer)
    const { wrapper } = await mountAt('/account/addresses/new')
    expect(leafletState.removed).toBe(0)
    wrapper.unmount()
    expect(leafletState.removed).toBe(1)
  })

  it('builds no map when unmounted while Leaflet is still loading', async () => {
    backend(customer)
    const gate = deferred()
    leafletState.gate = gate.promise
    const { wrapper } = await mountAt('/account/addresses/new')
    wrapper.unmount()
    gate.resolve()
    await flushPromises()
    expect(leafletState.views).toHaveLength(0)
    expect(leafletState.tiles).toHaveLength(0)
  })

  it('ignores a geolocation answer that arrives after unmount', async () => {
    backend(customer)
    const pending: { answer: ((position: unknown) => void) | null } = { answer: null }
    vi.stubGlobal('navigator', { ...navigator, geolocation: { getCurrentPosition: (ok: (position: unknown) => void) => { pending.answer = ok } } })
    const { wrapper } = await mountAt('/account/addresses/new')
    await wrapper.find('[data-test="locate"]').trigger('click')
    const views = leafletState.views.length
    wrapper.unmount()
    pending.answer?.({ coords: { latitude: 40.8, longitude: 72.3 } })
    await flushPromises()
    expect(leafletState.markers).toHaveLength(0)
    expect(leafletState.views).toHaveLength(views)
  })

  it('keeps the newest list when load responses arrive out of order', async () => {
    setActivePinia(createPinia())
    const store = useAddressesStore()
    store.owner = 'u1'
    const slow = deferred()
    const answers = [
      async () => {
        await slow.promise
        return { items: [address({ landmark: 'Eski' })] }
      },
      async () => ({ items: [address({ landmark: 'Yangi' })] })
    ]
    const client = { list: () => (answers.shift() ?? answers[0])!() } as unknown as Parameters<typeof store.load>[0]
    const first = store.load(client)
    await store.load(client)
    slow.resolve()
    await first
    expect(store.items.map((item) => item.landmark)).toEqual(['Yangi'])
    expect(store.state).toBe('ready')
  })

  it('reloads the list when the same customer signs in again', async () => {
    const api = backend(customer, [address()])
    const { wrapper } = await mountAt('/account/addresses')
    useAddressesStore().resetForSession()
    await flushPromises()
    expect(api.calls.filter((call) => call.method === 'GET' && call.url === '/api/me/addresses')).toHaveLength(2)
    expect(wrapper.findAll('[data-test="address-landmark"]').map((node) => node.text())).toEqual(['Eski bozor yonida'])
  })

  it('keeps the MainButton text in the current language, shows progress while saving and hides it for a missing address', async () => {
    const api = backend(customer)
    const main = { setText: vi.fn(), enable: vi.fn(), disable: vi.fn(), onClick: vi.fn(), offClick: vi.fn(), show: vi.fn(), hide: vi.fn(), showProgress: vi.fn(), hideProgress: vi.fn() }
    fakeWebApp({ MainButton: main })
    const { wrapper, router, i18n } = await mountAt('/account/addresses/new')
    i18n.global.locale.value = 'ru'
    await flushPromises()
    expect(main.setText).toHaveBeenLastCalledWith('Сохранить')
    leafletState.clicks[0]?.({ latlng: latlng(40.79, 72.35) })
    await wrapper.find('[data-test="landmark"]').setValue('Koʻk darvoza')
    const gate = deferred()
    api.hold['POST /api/me/addresses'] = gate.promise
    const click = main.onClick.mock.calls.at(-1)?.[0] as () => void
    click()
    await flushPromises()
    expect(main.disable).toHaveBeenCalled()
    expect(main.showProgress).toHaveBeenCalled()
    gate.resolve()
    await flushPromises()
    expect(main.hideProgress).toHaveBeenCalled()
    expect(router.currentRoute.value.name).toBe('customer-addresses')
  })

  it('hides the MainButton while the edited address is not found', async () => {
    backend(customer)
    const main = { setText: vi.fn(), enable: vi.fn(), disable: vi.fn(), onClick: vi.fn(), offClick: vi.fn(), show: vi.fn(), hide: vi.fn() }
    fakeWebApp({ MainButton: main })
    const { wrapper } = await mountAt('/account/addresses/missing')
    expect(wrapper.find('[data-test="address-missing"]').exists()).toBe(true)
    expect(main.hide).toHaveBeenCalled()
    expect(main.show.mock.calls.length).toBeLessThanOrEqual(main.hide.mock.calls.length)
  })

  it('tells the customer to wait when saving while another action is running', async () => {
    backend(customer, [address()])
    const { wrapper } = await mountAt('/account/addresses/a1')
    useAddressesStore().pending = 'default:a2'
    await wrapper.find('[data-test="address-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="address-error"]').text()).toBe('Biroz kuting, oldingi amal tugamadi.')
  })

  it('translates the new address error codes in every language', () => {
    for (const locale of ['uz', 'ru', 'en'] as const) {
      const errors = (messages[locale] as { errors: { address: Record<string, string> } }).errors.address
      expect(errors.label_invalid).toBeTruthy()
      expect(errors.default_conflict).toBeTruthy()
      expect(errors.busy).toBeTruthy()
    }
  })
})

describe('addresses page default hint', () => {
  it('tells the customer the default address is used for delivery', async () => {
    backend(customer, [address()])
    const { wrapper } = await mountAt('/account/addresses')
    expect(wrapper.get('[data-test="addresses-default-hint"]').text()).toBe('Buyurtmalar asosiy manzilga yetkaziladi.')
  })
})
