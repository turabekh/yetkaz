// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import SettingsPage from '../src/ui/admin/SettingsPage.vue'
import { messages } from '../src/core/i18n'
import type { Setting } from '../src/core/api/types'
import { makeSetting } from './settingFactory'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const minTotal = makeSetting()
const ratio = makeSetting({
  key: 'voice.match_ratio',
  group: 'voice',
  type: 'decimal',
  label: 'Match ratio',
  description: 'How sure the matcher must be',
  default: '0.70',
  value: '0.80',
  min: '0',
  max: '1',
  overridden: true,
  updated_by_username: 'ali',
  updated_at: '2026-11-18T05:06:07Z'
})
const botToken = makeSetting({
  key: 'telegram.webhook_secret',
  scope: 'platform',
  group: 'telegram',
  type: 'str',
  label: 'Bot token',
  description: 'Telegram bot token',
  default: null,
  value: null,
  secret: true,
  read_only: true,
  is_set: false,
  env_var: 'TELEGRAM_WEBHOOK_SECRET'
})
const storeName = makeSetting({
  key: 'store.name',
  group: 'store',
  type: 'str',
  label: 'Store name',
  description: 'Shown to customers',
  default: 'Yetkaz',
  value: 'Yetkaz'
})

type Handler = (url: string, init?: RequestInit) => Response

function stubApi(items: Setting[], handler: Handler = () => json({}, 500)) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/admin/settings' && (!init?.method || init.method === 'GET')) return json({ items })
    return handler(url, init)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

async function mountPage() {
  const wrapper = mount(SettingsPage, {
    attachTo: document.body,
    global: {
      plugins: [createPinia(), createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' }, 'router-link': { props: ['to'], template: '<a :href="to"><slot /></a>' } }
    }
  })
  await flushPromises()
  return wrapper
}

function row(wrapper: Awaited<ReturnType<typeof mountPage>>, key: string) {
  return wrapper.get(`[data-test="setting-row"][data-key="${key}"]`)
}

describe('settings page', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('groups rows in the registry group order with translated titles', async () => {
    stubApi([botToken, minTotal, ratio, storeName])
    const wrapper = await mountPage()
    expect(wrapper.findAll('[data-test="settings-group"] h2').map((h) => h.text())).toEqual([
      'Store',
      'Orders',
      'Voice',
      'Telegram'
    ])
    expect(row(wrapper, 'voice.match_ratio').text()).toContain('Default: 0.70')
    expect(row(wrapper, 'voice.match_ratio').text()).toContain('Changed by ali · 18/11/2026, 10:06:07')
    expect(row(wrapper, 'order.min_total').text()).toContain('Never changed')
  })

  it('filters rows by key, label or description and shows an empty state', async () => {
    stubApi([botToken, minTotal, ratio, storeName])
    const wrapper = await mountPage()
    const search = wrapper.get('[data-test="settings-search"]')

    await search.setValue('matcher')
    expect(wrapper.findAll('[data-test="setting-row"]').map((r) => r.attributes('data-key'))).toEqual(['voice.match_ratio'])

    await search.setValue('store.na')
    expect(wrapper.findAll('[data-test="setting-row"]').map((r) => r.attributes('data-key'))).toEqual(['store.name'])

    await search.setValue('nothing-like-this')
    expect(wrapper.find('[data-test="settings-empty"]').exists()).toBe(true)
  })

  it('enables save only for a valid change and sends the typed value', async () => {
    const updated = { ...minTotal, value: 50000, overridden: true, updated_by_username: 'zara', updated_at: '2026-11-18T07:00:00Z' }
    const fetchFn = stubApi([minTotal], () => json(updated))
    const wrapper = await mountPage()
    const save = () => row(wrapper, 'order.min_total').get('[data-test="setting-save"]')

    expect(save().attributes('disabled')).toBeDefined()
    await row(wrapper, 'order.min_total').get('[data-test="setting-input"]').setValue('12.5')
    expect(save().attributes('disabled')).toBeDefined()
    expect(row(wrapper, 'order.min_total').get('[data-test="setting-error"]').text()).toContain('Wrong kind of value')

    await row(wrapper, 'order.min_total').get('[data-test="setting-input"]').setValue('50000')
    expect(save().attributes('disabled')).toBeUndefined()
    await save().trigger('click')
    await flushPromises()

    const put = fetchFn.mock.calls.find(([, init]) => init?.method === 'PUT')
    expect(put?.[0]).toBe('/api/admin/settings/order.min_total')
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ value: 50000 })
    expect(row(wrapper, 'order.min_total').text()).toContain('Changed by zara')
    expect(row(wrapper, 'order.min_total').find('[data-test="setting-saved"]').exists()).toBe(true)
    expect(row(wrapper, 'order.min_total').find('[data-test="setting-reset"]').exists()).toBe(true)
  })

  it('sends decimals as strings', async () => {
    const fetchFn = stubApi([ratio], () => json({ ...ratio, value: '0.75' }))
    const wrapper = await mountPage()
    await row(wrapper, 'voice.match_ratio').get('[data-test="setting-input"]').setValue('0,75')
    await row(wrapper, 'voice.match_ratio').get('[data-test="setting-save"]').trigger('click')
    await flushPromises()
    const put = fetchFn.mock.calls.find(([, init]) => init?.method === 'PUT')
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ value: '0.75' })
  })

  it('resets an overridden row with DELETE and shows the default again', async () => {
    const fetchFn = stubApi([ratio, minTotal], () => json({ ...ratio, value: '0.70', overridden: false }))
    const wrapper = await mountPage()
    expect(row(wrapper, 'order.min_total').find('[data-test="setting-reset"]').exists()).toBe(false)

    await row(wrapper, 'voice.match_ratio').get('[data-test="setting-reset"]').trigger('click')
    await flushPromises()

    const del = fetchFn.mock.calls.find(([, init]) => init?.method === 'DELETE')
    expect(del?.[0]).toBe('/api/admin/settings/voice.match_ratio')
    const input = row(wrapper, 'voice.match_ratio').get<HTMLInputElement>('[data-test="setting-input"]')
    expect(input.element.value).toBe('0.70')
    expect(row(wrapper, 'voice.match_ratio').find('[data-test="setting-reset"]').exists()).toBe(false)
  })

  it('shows a secret as set or not set with its env var and no input', async () => {
    stubApi([botToken, { ...botToken, key: 'payments.click_secret', group: 'payments', is_set: true, env_var: 'CLICK_SECRET_KEY' }])
    const wrapper = await mountPage()
    const unset = row(wrapper, 'telegram.webhook_secret')
    expect(unset.find('[data-test="setting-input"]').exists()).toBe(false)
    expect(unset.find('[data-test="setting-save"]').exists()).toBe(false)
    expect(unset.get('[data-test="setting-set-state"]').text()).toBe('Not set')
    expect(unset.text()).toContain('TELEGRAM_WEBHOOK_SECRET')
    const set = row(wrapper, 'payments.click_secret')
    expect(set.get('[data-test="setting-set-state"]').text()).toBe('Set by the platform')
    expect(set.text()).toContain('CLICK_SECRET_KEY')
  })

  it('shows a translated 422 error on the row that failed', async () => {
    stubApi([minTotal, storeName], () =>
      json({ code: 'settings.out_of_range', message: 'x', fields: { 'order.min_total': 'out_of_range' } }, 422)
    )
    const wrapper = await mountPage()
    await row(wrapper, 'order.min_total').get('[data-test="setting-input"]').setValue('-5')
    await row(wrapper, 'order.min_total').get('[data-test="setting-save"]').trigger('click')
    await flushPromises()

    expect(row(wrapper, 'order.min_total').get('[data-test="setting-error"]').text()).toBe('Outside the allowed range')
    expect(row(wrapper, 'store.name').find('[data-test="setting-error"]').exists()).toBe(false)
  })

  it('shows an error with retry when the list fails to load', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ code: 'auth.forbidden_role', message: 'x' }, 403)))
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="settings-error"]').text()).toContain('You are not allowed to do this.')
  })
})
