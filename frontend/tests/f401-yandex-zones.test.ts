// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import DeliveryZonesPage from '../src/ui/admin/delivery/DeliveryZonesPage.vue'

import { fallbackLocale, messages } from '../src/core/i18n'

import type { DeliveryZone } from '../src/core/api/delivery'
import { draftOf, emptyDraft, validateZone } from '../src/core/domain/delivery'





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


function zone(overrides: Partial<DeliveryZone> = {}): DeliveryZone {
  return { id: 'z1', name: 'Markaz', centre_lat: '40.782100', centre_lng: '72.344200', radius_km: '3.00', fee: 8000, free_from: null, active: true, ...overrides }
}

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

describe('yandex only zones', () => {
  it('maps the toggle between draft and input', () => {
    expect(emptyDraft().yandexOnly).toBe(false)
    expect(draftOf(zone({ yandex_only: true })).yandexOnly).toBe(true)
    const result = validateZone({ ...draftOf(zone()), yandexOnly: true })
    expect(result.input?.yandex_only).toBe(true)
  })

  it('marks yandex only zones in the list and saves the toggle with its hint', async () => {
    let items = [zone(), zone({ id: 'z2', name: 'Shimol', yandex_only: true })]
    const calls = stubFetch((url, method, body) => {
      if (url === '/api/public/maps') return json(maps)
      if (url === '/api/admin/delivery-zones' && method === 'GET') return json({ items })
      if (url === '/api/admin/delivery-zones/z1' && method !== 'GET') {
        items = [{ ...zone(), ...(body as object) } as DeliveryZone, items[1] as DeliveryZone]
        return json(items[0])
      }
      return null
    })
    const { mountIt } = await mountWith(DeliveryZonesPage, [{ path: '/admin/settings', name: 'admin-settings' }])
    const wrapper = mountIt()
    await flushPromises()
    const rows = wrapper.findAll('[data-test="zone-row"]')
    expect(rows[0]?.find('[data-test="zone-row-yandex"]').exists()).toBe(false)
    expect(rows[1]?.find('[data-test="zone-row-yandex"]').text()).toBe('Faqat Yandex')
    await wrapper.find('[data-test="zone-edit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="zone-yandex-hint"]').text()).toContain('naqd oʻchiriladi')
    const toggle = wrapper.find('[data-test="zone-yandex-only"]')
    expect((toggle.element as HTMLInputElement).checked).toBe(false)
    await toggle.setValue(true)
    await wrapper.find('[data-test="zone-panel"]').trigger('submit')
    await flushPromises()
    expect(calls.find((call) => call.url === '/api/admin/delivery-zones/z1' && call.method !== 'GET')?.body).toMatchObject({ yandex_only: true })
    expect(wrapper.findAll('[data-test="zone-row"]')[0]?.find('[data-test="zone-row-yandex"]').exists()).toBe(true)
  })
})
