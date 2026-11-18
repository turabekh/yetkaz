// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import FlagsPage from '../src/ui/admin/FlagsPage.vue'
import { messages } from '../src/core/i18n'
import type { AdminFlag } from '../src/core/api/types'
import { useFlagsStore } from '../src/core/stores/flags'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function makeFlag(overrides: Partial<AdminFlag> = {}): AdminFlag {
  return {
    key: 'pay.click',
    label: 'Click payments',
    description: 'Let customers pay with Click',
    default: false,
    enabled: false,
    overridden: false,
    updated_by: null,
    updated_by_username: null,
    updated_at: null,
    ...overrides
  }
}

const click = makeFlag()
const mic = makeFlag({
  key: 'voice.app_mic',
  label: 'Mic in the app',
  description: 'Show the mic button',
  enabled: true,
  overridden: true,
  updated_by: 'u1',
  updated_by_username: 'ali',
  updated_at: '2026-11-18T05:06:07Z'
})

type Handler = (url: string, init?: RequestInit) => Response

function stubApi(items: AdminFlag[], handler: Handler = () => json({}, 500)) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/admin/flags' && (!init?.method || init.method === 'GET')) return json({ items })
    return handler(url, init)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

async function mountPage(locale = 'en') {
  const pinia = createPinia()
  const wrapper = mount(FlagsPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return { wrapper, pinia }
}

function row(wrapper: Awaited<ReturnType<typeof mountPage>>['wrapper'], key: string) {
  return wrapper.get(`[data-test="flag-row"][data-key="${key}"]`)
}

describe('flags page', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('lists flags with label, description, default and last change in Tashkent time', async () => {
    stubApi([click, mic])
    const { wrapper } = await mountPage()
    expect(wrapper.findAll('[data-test="flag-row"]').map((r) => r.attributes('data-key'))).toEqual(['pay.click', 'voice.app_mic'])
    expect(row(wrapper, 'pay.click').text()).toContain('Click payments')
    expect(row(wrapper, 'pay.click').text()).toContain('Let customers pay with Click')
    expect(row(wrapper, 'pay.click').text()).toContain('Default: Off')
    expect(row(wrapper, 'pay.click').get('[data-test="flag-last-change"]').text()).toContain('Never changed')
    expect(row(wrapper, 'voice.app_mic').get('[data-test="flag-last-change"]').text()).toContain('Changed by ali · 18/11/2026, 10:06:07')
    expect(row(wrapper, 'pay.click').find('[data-test="flag-reset"]').exists()).toBe(false)
    expect(row(wrapper, 'voice.app_mic').find('[data-test="flag-reset"]').exists()).toBe(true)
  })

  it('renders each toggle as a labelled switch with its state in words', async () => {
    stubApi([click, mic])
    const { wrapper } = await mountPage()
    const input = row(wrapper, 'voice.app_mic').get<HTMLInputElement>('[data-test="flag-switch"]')
    expect(input.attributes('role')).toBe('switch')
    expect(input.element.checked).toBe(true)
    const label = wrapper.get(`label[for="${input.attributes('id')}"]`)
    expect(label.text()).toBe('Mic in the app')
    expect(row(wrapper, 'voice.app_mic').get('[data-test="flag-state"]').text()).toBe('On')
    expect(row(wrapper, 'pay.click').get('[data-test="flag-state"]').text()).toBe('Off')
  })

  it('sends PUT with enabled and shows the returned row', async () => {
    const updated = { ...click, enabled: true, overridden: true, updated_by_username: 'zara', updated_at: '2026-11-18T07:00:00Z' }
    const fetchFn = stubApi([click], () => json(updated))
    const { wrapper, pinia } = await mountPage()
    await row(wrapper, 'pay.click').get('[data-test="flag-switch"]').setValue(true)
    await flushPromises()

    const put = fetchFn.mock.calls.find(([, init]) => init?.method === 'PUT')
    expect(put?.[0]).toBe('/api/admin/flags/pay.click')
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ enabled: true })
    expect(row(wrapper, 'pay.click').get('[data-test="flag-state"]').text()).toBe('On')
    expect(row(wrapper, 'pay.click').text()).toContain('Changed by zara · 18/11/2026, 12:00:00')
    expect(row(wrapper, 'pay.click').find('[data-test="flag-saved"]').exists()).toBe(true)
    expect(row(wrapper, 'pay.click').find('[data-test="flag-reset"]').exists()).toBe(true)
    expect(useFlagsStore(pinia).on('pay.click')).toBe(true)
  })

  it('resets an overridden flag with DELETE', async () => {
    const fetchFn = stubApi([mic], () => json({ ...mic, enabled: false, overridden: false }))
    const { wrapper } = await mountPage()
    await row(wrapper, 'voice.app_mic').get('[data-test="flag-reset"]').trigger('click')
    await flushPromises()

    const del = fetchFn.mock.calls.find(([, init]) => init?.method === 'DELETE')
    expect(del?.[0]).toBe('/api/admin/flags/voice.app_mic')
    expect(row(wrapper, 'voice.app_mic').get('[data-test="flag-state"]').text()).toBe('Off')
    expect(row(wrapper, 'voice.app_mic').find('[data-test="flag-reset"]').exists()).toBe(false)
  })

  it.each([
    ['en', 'This flag no longer exists. Reload the page.'],
    ['uz', 'Bu flag endi mavjud emas. Sahifani yangilang.'],
    ['ru', 'Этого флага больше нет. Обновите страницу.']
  ])('translates an unknown key error in %s', async (locale, text) => {
    stubApi([click], () => json({ code: 'flags.unknown_key', message: 'x', fields: { 'pay.click': 'unknown_key' } }, 404))
    const { wrapper } = await mountPage(locale)
    await row(wrapper, 'pay.click').get('[data-test="flag-switch"]').setValue(true)
    await flushPromises()
    expect(row(wrapper, 'pay.click').get('[data-test="flag-error"]').text()).toBe(text)
  })

  it('puts the switch back when a toggle fails', async () => {
    stubApi([click], () => json({ code: 'internal', message: 'x', fields: null }, 500))
    const { wrapper } = await mountPage()
    const input = row(wrapper, 'pay.click').get('[data-test="flag-switch"]')
    await input.setValue(true)
    await flushPromises()
    expect((input.element as HTMLInputElement).checked).toBe(false)
    expect(row(wrapper, 'pay.click').get('[data-test="flag-state"]').text()).toBe('Off')
  })

  it('shows an empty state when no flags are registered', async () => {
    stubApi([])
    const { wrapper } = await mountPage()
    expect(wrapper.find('[data-test="flags-empty"]').exists()).toBe(true)
  })

  it('shows an error with retry when the list fails to load', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ code: 'auth.forbidden_role', message: 'x' }, 403)))
    const { wrapper } = await mountPage()
    expect(wrapper.get('[data-test="flags-error"]').text()).toContain('You are not allowed to do this.')
  })
})
