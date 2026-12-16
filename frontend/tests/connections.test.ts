// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import ConnectionsPage from '../src/ui/admin/connections/ConnectionsPage.vue'
import SettingsPage from '../src/ui/admin/SettingsPage.vue'
import { messages } from '../src/core/i18n'
import { adminNav } from '../src/core/domain/adminNav'
import { connectionKeys } from '../src/core/domain/connections'
import type { Setting, TelegramStatus } from '../src/core/api/types'
import { makeSetting } from './settingFactory'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function shopSetting(key: string, overrides: Partial<Setting> = {}): Setting {
  const secret = key.endsWith('_token') || key.endsWith('_secret_key')
  return makeSetting({
    key,
    group: key.split('.')[0] ?? 'system',
    type: 'str',
    label: key,
    description: key,
    default: null,
    value: null,
    min: null,
    max: null,
    secret,
    is_set: false,
    scope: 'shop',
    source: 'none',
    ...overrides
  })
}

function allConnectionSettings(overrides: Record<string, Partial<Setting>> = {}): Setting[] {
  return connectionKeys.map((key) => shopSetting(key, overrides[key]))
}

function status(overrides: Partial<TelegramStatus> = {}): TelegramStatus {
  return {
    token_set: true,
    source: 'shop',
    bot_username: 'ali_shop_bot',
    webhook: 'ok',
    webhook_url: 'https://example.test/hook',
    last_error: null,
    checked_at: '2026-12-16T05:00:00Z',
    ...overrides
  }
}

type Handler = (url: string, init?: RequestInit) => Response
type StatusSource = () => Response

function stubApi(items: Setting[], statusSource: StatusSource, handler: Handler = () => json({}, 500)) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    if (url === '/api/admin/settings' && method === 'GET') return json({ items })
    if (url === '/api/admin/telegram/status') return statusSource()
    return handler(url, init)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function callsTo(fetchFn: ReturnType<typeof stubApi>, method: string) {
  return fetchFn.mock.calls.filter(([, init]) => (init?.method ?? 'GET') === method)
}

function statusCalls(fetchFn: ReturnType<typeof stubApi>) {
  return fetchFn.mock.calls.filter(([url]) => url === '/api/admin/telegram/status')
}

const routerLinkStub = { props: ['to'], template: '<a :href="to"><slot /></a>' }

function mountOptions(locale: string) {
  return {
    attachTo: document.body,
    global: {
      plugins: [createPinia(), createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]] as never,
      stubs: {
        'q-icon': true,
        'q-spinner': true,
        'q-page': { template: '<div><slot /></div>' },
        'router-link': routerLinkStub
      }
    }
  }
}

async function mountPage(locale = 'uz') {
  const wrapper = mount(ConnectionsPage, mountOptions(locale))
  await flushPromises()
  return wrapper
}

type Wrapper = Awaited<ReturnType<typeof mountPage>>

function card(wrapper: Wrapper, id: string) {
  return wrapper.get(`[data-test="connection-card"][data-card="${id}"]`)
}

function input(wrapper: Wrapper, key: string) {
  return wrapper.get(`[data-test="connection-field"][data-key="${key}"] [data-test="connection-input"]`)
}

const notFound: StatusSource = () => json({ code: 'not_found', message: 'x' }, 404)

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('connections page', () => {
  it('renders one card per service from the settings list', async () => {
    stubApi(allConnectionSettings({ 'payments.click_service_id': { value: '777', is_set: true, source: 'shop' } }), notFound)
    const wrapper = await mountPage()
    expect(wrapper.findAll('[data-test="connection-card"]').map((item) => item.attributes('data-card'))).toEqual([
      'telegram',
      'click',
      'payme',
      'yandex'
    ])
    expect(card(wrapper, 'click').findAll('[data-test="connection-field"]')).toHaveLength(4)
    expect(card(wrapper, 'payme').findAll('[data-test="connection-field"]')).toHaveLength(3)
    expect((input(wrapper, 'payments.click_service_id').element as HTMLInputElement).value).toBe('777')
    expect(card(wrapper, 'telegram').get('[data-test="telegram-howto"]').text()).toContain('@BotFather')
    expect(card(wrapper, 'click').get('[data-test="connection-flag-note"] a').attributes('href')).toBe('/admin/flags')
    expect(card(wrapper, 'click').get('[data-test="connection-chip"]').text()).toBe('Toʻliq emas')
  })

  it('saves the token with PUT, empties the field and shows the new hint', async () => {
    const fetchFn = stubApi(allConnectionSettings(), notFound, (url, init) => {
      if (url === '/api/admin/settings/telegram.bot_token' && init?.method === 'PUT') {
        return json(shopSetting('telegram.bot_token', { is_set: true, source: 'shop', hint: '…a1b2' }))
      }
      return json({}, 500)
    })
    const wrapper = await mountPage()
    const field = input(wrapper, 'telegram.bot_token')
    expect(field.attributes('type')).toBe('password')
    expect(card(wrapper, 'telegram').get('[data-test="connection-save"]').attributes('disabled')).toBeDefined()
    await field.setValue('123456:ABC-secret-a1b2')
    await card(wrapper, 'telegram').get('[data-test="connection-reveal"]').trigger('click')
    expect(input(wrapper, 'telegram.bot_token').attributes('type')).toBe('text')
    await card(wrapper, 'telegram').get('[data-test="connection-save"]').trigger('click')
    await flushPromises()

    const puts = callsTo(fetchFn, 'PUT')
    expect(puts).toHaveLength(1)
    expect(puts[0]![0]).toBe('/api/admin/settings/telegram.bot_token')
    expect(JSON.parse(String(puts[0]![1]?.body))).toEqual({ value: '123456:ABC-secret-a1b2' })
    const after = input(wrapper, 'telegram.bot_token')
    expect((after.element as HTMLInputElement).value).toBe('')
    expect(after.attributes('type')).toBe('password')
    expect(after.attributes('placeholder')).toBe('…a1b2 saqlangan')
    expect(wrapper.html()).not.toContain('ABC-secret')
    expect(card(wrapper, 'telegram').get('[data-test="connection-chip"]').text()).toBe('Sozlangan')
  })

  it('asks before clearing and then sends DELETE', async () => {
    const fetchFn = stubApi(
      allConnectionSettings({ 'telegram.bot_token': { is_set: true, source: 'shop', hint: '…a1b2' } }),
      notFound,
      (url, init) => {
        if (url === '/api/admin/settings/telegram.bot_token' && init?.method === 'DELETE') return json(shopSetting('telegram.bot_token'))
        return json({}, 500)
      }
    )
    const wrapper = await mountPage()
    await card(wrapper, 'telegram').get('[data-test="connection-disconnect"]').trigger('click')
    expect(callsTo(fetchFn, 'DELETE')).toHaveLength(0)
    expect(card(wrapper, 'telegram').get('[data-test="connection-confirm"]').text()).toContain('Ulanish uzilsinmi?')
    await card(wrapper, 'telegram').get('[data-test="connection-confirm-no"]').trigger('click')
    expect(callsTo(fetchFn, 'DELETE')).toHaveLength(0)
    await card(wrapper, 'telegram').get('[data-test="connection-disconnect"]').trigger('click')
    await card(wrapper, 'telegram').get('[data-test="connection-confirm-yes"]').trigger('click')
    await flushPromises()

    const deletes = callsTo(fetchFn, 'DELETE')
    expect(deletes.map(([url]) => url)).toEqual(['/api/admin/settings/telegram.bot_token'])
    expect(input(wrapper, 'telegram.bot_token').attributes('placeholder')).toBe('Kiritilmagan')
    expect(card(wrapper, 'telegram').find('[data-test="connection-disconnect"]').exists()).toBe(false)
    expect(card(wrapper, 'telegram').get('[data-test="connection-chip"]').text()).toBe('Toʻliq emas')
  })

  it('shows the token message on a 422 and keeps the typed value', async () => {
    stubApi(allConnectionSettings(), notFound, () =>
      json({ code: 'settings.invalid', message: 'x', fields: { 'telegram.bot_token': 'invalid' } }, 422)
    )
    const wrapper = await mountPage()
    await input(wrapper, 'telegram.bot_token').setValue('oops')
    await card(wrapper, 'telegram').get('[data-test="connection-save"]').trigger('click')
    await flushPromises()
    expect(card(wrapper, 'telegram').get('[data-test="connection-error"]').text()).toBe(
      'Token notoʻgʻri koʻrinadi. BotFather bergan tokenni toʻliq nusxalang.'
    )
    expect((input(wrapper, 'telegram.bot_token').element as HTMLInputElement).value).toBe('oops')
    expect(card(wrapper, 'telegram').get('[data-test="connection-chip"]').text()).toBe('Toʻliq emas')
    expect(card(wrapper, 'click').find('[data-test="connection-error"]').exists()).toBe(false)
  })

  it('shows the connected state with the bot username', async () => {
    stubApi(allConnectionSettings(), () => json(status()))
    const wrapper = await mountPage()
    const line = wrapper.get('[data-test="telegram-status"]')
    expect(line.text()).toBe('Ulangan @ali_shop_bot')
    expect(line.attributes('data-state')).toBe('ok')
  })

  it('shows the error text and the not connected state', async () => {
    stubApi(allConnectionSettings(), () => json(status({ webhook: 'error', last_error: 'Unauthorized' })))
    const failed = await mountPage()
    expect(failed.get('[data-test="telegram-status"]').text()).toBe('Xato: Unauthorized')
    failed.unmount()

    stubApi(allConnectionSettings(), () => json(status({ webhook: 'not_configured', token_set: false, bot_username: null })))
    const off = await mountPage()
    expect(off.get('[data-test="telegram-status"]').text()).toBe('Ulanmagan')
  })

  it('shows no status line when the status endpoint answers 404', async () => {
    stubApi(allConnectionSettings(), notFound)
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="telegram-status"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="connection-card"]')).toHaveLength(4)
  })

  it('polls again after 20 seconds while pending and stops once connected or unmounted', async () => {
    vi.useFakeTimers()
    let current = status({ webhook: 'pending', bot_username: null })
    const fetchFn = stubApi(allConnectionSettings(), () => json(current))
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe('Tekshirilmoqda…')
    expect(statusCalls(fetchFn)).toHaveLength(1)

    await vi.advanceTimersByTimeAsync(19000)
    expect(statusCalls(fetchFn)).toHaveLength(1)
    current = status()
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()
    expect(statusCalls(fetchFn)).toHaveLength(2)
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe('Ulangan @ali_shop_bot')

    await vi.advanceTimersByTimeAsync(60000)
    expect(statusCalls(fetchFn)).toHaveLength(2)

    wrapper.unmount()
    current = status({ webhook: 'pending' })
    const second = await mountPage()
    expect(statusCalls(fetchFn)).toHaveLength(3)
    second.unmount()
    await vi.advanceTimersByTimeAsync(60000)
    expect(statusCalls(fetchFn)).toHaveLength(3)
  })

  it('shows checking after a token save and polls until the bot is connected', async () => {
    vi.useFakeTimers()
    let current = status({ webhook: 'not_configured', token_set: false, bot_username: null })
    const fetchFn = stubApi(allConnectionSettings(), () => json(current), () =>
      json(shopSetting('telegram.bot_token', { is_set: true, source: 'shop', hint: '…a1b2' }))
    )
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe('Ulanmagan')
    await input(wrapper, 'telegram.bot_token').setValue('123456:ABC')
    await card(wrapper, 'telegram').get('[data-test="connection-save"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe('Tekshirilmoqda…')
    const before = statusCalls(fetchFn).length

    current = status()
    await vi.advanceTimersByTimeAsync(20000)
    await flushPromises()
    expect(statusCalls(fetchFn)).toHaveLength(before + 1)
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe('Ulangan @ali_shop_bot')
  })

  it('sends only the changed Click fields and flips the chip to configured', async () => {
    const fetchFn = stubApi(
      allConnectionSettings({
        'payments.click_service_id': { value: '111', is_set: true, source: 'shop' },
        'payments.click_merchant_id': { value: '222', is_set: true, source: 'shop' }
      }),
      notFound,
      (url, init) => {
        const key = decodeURIComponent(url.replace('/api/admin/settings/', ''))
        if (init?.method !== 'PUT') return json({}, 500)
        const value = (JSON.parse(String(init.body)) as { value: string }).value
        return json(
          shopSetting(key, key.endsWith('secret_key') ? { is_set: true, source: 'shop', hint: '…9z9z' } : { value, is_set: true, source: 'shop' })
        )
      }
    )
    const wrapper = await mountPage()
    expect(card(wrapper, 'click').get('[data-test="connection-chip"]').text()).toBe('Toʻliq emas')
    await input(wrapper, 'payments.click_merchant_id').setValue('333')
    await input(wrapper, 'payments.click_secret_key').setValue('click-secret-9z9z')
    await card(wrapper, 'click').get('[data-test="connection-save"]').trigger('click')
    await flushPromises()

    const puts = callsTo(fetchFn, 'PUT')
    expect(puts.map(([url]) => url)).toEqual([
      '/api/admin/settings/payments.click_merchant_id',
      '/api/admin/settings/payments.click_secret_key'
    ])
    expect(JSON.parse(String(puts[0]![1]?.body))).toEqual({ value: '333' })
    expect(card(wrapper, 'click').get('[data-test="connection-chip"]').text()).toBe('Sozlangan')
    expect((input(wrapper, 'payments.click_merchant_id').element as HTMLInputElement).value).toBe('333')
    expect((input(wrapper, 'payments.click_secret_key').element as HTMLInputElement).value).toBe('')
    expect(input(wrapper, 'payments.click_secret_key').attributes('placeholder')).toBe('…9z9z saqlangan')
    expect(card(wrapper, 'click').get('[data-test="connection-saved"]').text()).toBe('Saqlandi')

    await card(wrapper, 'click').get('[data-test="connection-save"]').trigger('click')
    await flushPromises()
    expect(callsTo(fetchFn, 'PUT')).toHaveLength(2)
  })

  it('notes when a card takes its values from the platform and still allows an override', async () => {
    stubApi(allConnectionSettings({ 'telegram.bot_token': { is_set: true, source: 'environment' } }), notFound)
    const wrapper = await mountPage()
    expect(card(wrapper, 'telegram').get('[data-test="connection-platform-note"]').text()).toBe('Platforma sozlamasidan olinmoqda')
    expect(card(wrapper, 'click').find('[data-test="connection-platform-note"]').exists()).toBe(false)
    expect(card(wrapper, 'telegram').find('[data-test="connection-disconnect"]').exists()).toBe(false)
    await input(wrapper, 'telegram.bot_token').setValue('123456:NEW')
    expect(card(wrapper, 'telegram').get('[data-test="connection-save"]').attributes('disabled')).toBeUndefined()
  })

  it('shows an error with retry when the settings list fails', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ code: 'auth.forbidden_role', message: 'x' }, 403)))
    const wrapper = await mountPage('en')
    expect(wrapper.get('[data-test="connections-error"]').text()).toContain('You are not allowed to do this.')
    expect(wrapper.find('[data-test="connection-card"]').exists()).toBe(false)
  })

  it('has a drawer entry for owner and admin', () => {
    const entry = adminNav.find((item) => item.name === 'admin-connections')
    expect(entry?.to).toBe('/admin/connections')
    expect(entry?.roles).toEqual(['owner', 'admin'])
    expect(messages.uz.adminNav.connections).toBe('Ulanishlar')
    expect(messages.ru.adminNav.connections).toBe('Подключения')
    expect(messages.en.adminNav.connections).toBe('Connections')
  })
})

describe('generic settings page after connections moved out', () => {
  it('hides the ten connection keys, links to connections and labels platform settings', async () => {
    const platformSet = makeSetting({
      key: 'voice.stt_api_key',
      group: 'voice',
      type: 'str',
      label: 'Speech key',
      description: 'Speech to text key',
      default: null,
      value: null,
      secret: true,
      read_only: true,
      is_set: true,
      scope: 'platform',
      source: 'environment',
      env_var: 'STT_API_KEY'
    })
    const platformUnset = { ...platformSet, key: 'voice.llm_api_key', is_set: false, source: 'none' as const, env_var: 'LLM_API_KEY' }
    stubApi([makeSetting(), platformSet, platformUnset, ...allConnectionSettings()], notFound)
    const wrapper = mount(SettingsPage, mountOptions('uz'))
    await flushPromises()

    const keys = wrapper.findAll('[data-test="setting-row"]').map((item) => item.attributes('data-key'))
    expect(keys).toEqual(['order.min_total', 'voice.stt_api_key', 'voice.llm_api_key'])
    for (const key of connectionKeys) expect(keys).not.toContain(key)
    expect(wrapper.get('[data-test="settings-connections-link"]').attributes('href')).toBe('/admin/connections')
    expect(wrapper.get('[data-test="settings-connections-link"]').text()).toContain('Ulanishlar')

    const set = wrapper.get('[data-test="setting-row"][data-key="voice.stt_api_key"]')
    expect(set.get('[data-test="setting-set-state"]').text()).toBe('Platforma tomonidan oʻrnatilgan')
    expect(set.find('[data-test="setting-input"]').exists()).toBe(false)
    expect(set.find('[data-test="setting-save"]').exists()).toBe(false)
    const unset = wrapper.get('[data-test="setting-row"][data-key="voice.llm_api_key"]')
    expect(unset.get('[data-test="setting-set-state"]').text()).toBe('Oʻrnatilmagan')
    expect(unset.find('[data-test="setting-input"]').exists()).toBe(false)
  })
})
