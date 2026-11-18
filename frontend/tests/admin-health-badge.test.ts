// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar, QBtn, QIcon } from 'quasar'
import AdminHomePage from '../src/ui/admin/AdminHomePage.vue'
import type { FetchFn } from '../src/core/api/client'
import { defaultLocale, fallbackLocale, messages } from '../src/core/i18n'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function mountAdminHome() {
  return mount(AdminHomePage, {
    global: {
      plugins: [
        createPinia(),
        createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages }),
        [Quasar, {}]
      ],
      components: { QBtn, QIcon },
      stubs: { 'q-page': { template: '<main><slot /></main>' }, StockAlertsWidget: true }
    }
  })
}

describe('admin home health badge', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('asks /api/health on mount and shows working with the version', async () => {
    const fetchMock = vi.fn<FetchFn>(async () => jsonResponse({ status: 'ok', version: '0.1.0' }))
    vi.stubGlobal('fetch', fetchMock)

    const wrapper = mountAdminHome()
    await flushPromises()

    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/health')
    const pill = wrapper.get('[role="status"]')
    expect(pill.text()).toContain(messages.uz.health.ok)
    expect(pill.text()).toContain('v0.1.0')
    expect(wrapper.find('button').exists()).toBe(false)
  })

  it('shows down when the call fails and retries on tap', async () => {
    const fetchMock = vi.fn<FetchFn>(async () => jsonResponse({ code: 'unavailable' }, 503))
    vi.stubGlobal('fetch', fetchMock)

    const wrapper = mountAdminHome()
    await flushPromises()

    expect(wrapper.get('[role="status"]').text()).toContain(messages.uz.health.down)
    const retry = wrapper.get('button')
    expect(retry.text()).toContain(messages.uz.health.retry)

    await retry.trigger('click')
    await flushPromises()

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(fetchMock.mock.calls[1]?.[0]).toBe('/api/health')
  })
})
