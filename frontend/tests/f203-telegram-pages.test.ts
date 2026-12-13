// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import CustomerLayout from '../src/ui/customer/CustomerLayout.vue'
import StaffProfilePage from '../src/ui/staff/StaffProfilePage.vue'
import { defaultLocale, fallbackLocale, messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { fakeWebApp } from './telegramFake'

const blank = { template: '<div data-test="page" />' }
const customerMe = { id: 'c1', store_id: 's1', username: null, phone: null, full_name: 'Zara', roles: ['customer'], locale: 'uz', impersonator: null }
const staffMe = { id: 'u1', store_id: 's1', username: 'ali', roles: ['picker'], locale: 'uz', impersonator: null, telegram_linked: false }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function refusal(code: string, status: number) {
  return json({ code, message: 'x', fields: null }, status)
}

type Route = (url: string, init?: RequestInit) => Response

function stubFetch(route: Route) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => route(url, init))
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

async function mountWith(component: object, path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/',
        component,
        children: [
          { path: '', name: 'customer-home', component: blank },
          { path: 'account', name: 'customer-account', component: blank },
          { path: 'account/sign-in', name: 'customer-sign-in', component: blank },
          { path: 'staff/profile', name: 'staff-profile', component: blank }
        ]
      }
    ]
  })
  await router.push(path)
  const i18n = createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages })
  const wrapper = mount({ template: '<router-view />' }, {
    global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs: { 'q-icon': true, 'q-spinner': true } }
  })
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => localStorage.clear())
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('customer layout inside Telegram', () => {
  it('signs in once with init data, hides its own header and applies theme and safe area', async () => {
    const app = fakeWebApp()
    const fetchFn = stubFetch((url) => (url === '/api/auth/me' ? refusal('auth.not_signed_in', 401) : json(customerMe)))
    const { wrapper } = await mountWith(CustomerLayout, '/')
    const signIns = fetchFn.mock.calls.filter(([url]) => url === '/api/auth/telegram-webapp')
    expect(signIns).toHaveLength(1)
    expect(JSON.parse(String(signIns[0]?.[1]?.body))).toEqual({ init_data: 'query_id=1&hash=abc' })
    expect(useSessionStore().status).toBe('signed_in')
    expect(app.ready).toHaveBeenCalled()
    expect(wrapper.find('[data-test="layout-title"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="telegram-error"]').exists()).toBe(false)
    const surface = wrapper.get('[data-test="customer-surface"]')
    expect(surface.attributes('data-theme')).toBe('dark')
    const style = (surface.element as HTMLElement).style
    expect(style.getPropertyValue('--tg-bg-color')).toBe('#101010')
    expect(style.getPropertyValue('--tg-inset-top')).toBe('60px')
    app.colorScheme = 'light'
    app.emit('themeChanged')
    await flushPromises()
    expect(surface.attributes('data-theme')).toBe('light')
  })

  it('does not sign in again when a session already exists', async () => {
    fakeWebApp()
    const fetchFn = stubFetch(() => json(customerMe))
    await mountWith(CustomerLayout, '/')
    expect(fetchFn.mock.calls.some(([url]) => url === '/api/auth/telegram-webapp')).toBe(false)
  })

  it('shows a translated failure with a link to phone sign-in when init data is refused', async () => {
    fakeWebApp()
    stubFetch((url) => refusal(url === '/api/auth/me' ? 'auth.not_signed_in' : 'telegram.init_data_invalid', 401))
    const { wrapper } = await mountWith(CustomerLayout, '/')
    const alert = wrapper.get('[data-test="telegram-error"]')
    expect(alert.text()).toContain(messages.uz.errors.telegram.init_data_invalid)
    expect(wrapper.get('[data-test="telegram-phone-link"]').attributes('href')).toContain('/account/sign-in')
    expect(useSessionStore().status).toBe('signed_out')
  })

  it('shows the back button away from home, navigates back on tap, hides it on home and detaches on unmount', async () => {
    const app = fakeWebApp()
    stubFetch(() => json(customerMe))
    const { wrapper, router } = await mountWith(CustomerLayout, '/')
    expect(app.BackButton.hide).toHaveBeenCalled()
    expect(app.BackButton.show).not.toHaveBeenCalled()
    await router.push('/account')
    await flushPromises()
    expect(app.BackButton.show).toHaveBeenCalledOnce()
    const handler = app.BackButton.onClick.mock.calls[0]?.[0] as () => void
    const back = vi.spyOn(router, 'back')
    window.history.replaceState({ back: '/' }, '')
    handler()
    expect(back).toHaveBeenCalledOnce()
    window.history.replaceState(null, '')
    wrapper.unmount()
    expect(app.BackButton.offClick).toHaveBeenCalledWith(handler)
    expect(app.listeners('themeChanged')).toBe(0)
  })

  it('sends the back button to the home page when the Mini App opened directly on an inner page', async () => {
    const app = fakeWebApp()
    stubFetch(() => json(customerMe))
    window.history.replaceState(null, '')
    const { router } = await mountWith(CustomerLayout, '/account')
    const back = vi.spyOn(router, 'back')
    const handler = app.BackButton.onClick.mock.calls[0]?.[0] as () => void
    handler()
    await flushPromises()
    expect(back).not.toHaveBeenCalled()
    expect(router.currentRoute.value.name).toBe('customer-home')
    expect(app.BackButton.hide).toHaveBeenCalled()
  })

  it('keeps the normal header and never touches Telegram outside it', async () => {
    const fetchFn = stubFetch(() => refusal('auth.not_signed_in', 401))
    const { wrapper } = await mountWith(CustomerLayout, '/')
    expect(wrapper.find('[data-test="layout-title"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="layout-home-link"]').attributes('href')).toBe('/')
    expect(fetchFn.mock.calls.some(([url]) => url === '/api/auth/telegram-webapp')).toBe(false)
    expect(wrapper.get('[data-test="customer-surface"]').attributes('data-theme')).toBeUndefined()
  })
})

async function mountProfile(me: Record<string, unknown>, route: Route) {
  const fetchFn = stubFetch(route)
  const result = await mountWith(StaffProfilePage, '/')
  const session = useSessionStore()
  session.me = me as never
  session.status = 'signed_in'
  await flushPromises()
  return { ...result, fetchFn }
}

describe('staff profile Telegram linking', () => {
  it('requests a code, counts down to expiry and offers a new code', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    vi.setSystemTime(new Date('2026-11-19T10:00:00Z'))
    let issued = 0
    const { wrapper } = await mountProfile(staffMe, () => {
      issued += 1
      return json({ code: issued === 1 ? 'ABCD2345' : 'EFGH6789', expires_at: '2026-11-19T10:10:00Z', deep_link: null })
    })
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe(messages.uz.staffProfile.notLinked)
    await wrapper.get('[data-test="link-request"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="link-code"]').text()).toBe('ABCD2345')
    expect(wrapper.get('[data-test="link-countdown"]').text()).toBe('Kod yana 10:00 amal qiladi')
    expect(wrapper.find('[data-test="deep-link"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="link-command"]').text()).toBe('/link ABCD2345')
    vi.advanceTimersByTime(65_000)
    await flushPromises()
    expect(wrapper.get('[data-test="link-countdown"]').text()).toBe('Kod yana 8:55 amal qiladi')
    vi.advanceTimersByTime(600_000)
    await flushPromises()
    expect(wrapper.get('[data-test="link-expired"]').text()).toBe(messages.uz.staffProfile.expired)
    expect(wrapper.find('[data-test="link-instructions"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="link-request"]').text()).toContain(messages.uz.staffProfile.newCode)
  })

  it('shows the deep-link button when the bot username is known', async () => {
    const { wrapper } = await mountProfile(staffMe, () =>
      json({ code: 'ABCD2345', expires_at: new Date(Date.now() + 600_000).toISOString(), deep_link: 'https://t.me/shop_bot?start=link_ABCD2345' })
    )
    await wrapper.get('[data-test="link-request"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="deep-link"]').attributes('href')).toBe('https://t.me/shop_bot?start=link_ABCD2345')
    expect(wrapper.find('[data-test="link-instructions"]').exists()).toBe(false)
  })

  it('translates the refusal while viewing as another user and shows no code', async () => {
    const { wrapper } = await mountProfile(staffMe, () => refusal('impersonation.blocked', 403))
    await wrapper.get('[data-test="link-request"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="link-error"]').text()).toBe(messages.uz.errors.impersonation.blocked)
    expect(wrapper.find('[data-test="link-code"]').exists()).toBe(false)
  })

  it('unlinks only after confirmation and shows the not-linked state', async () => {
    const { wrapper, fetchFn } = await mountProfile({ ...staffMe, telegram_linked: true }, () => json({ ...staffMe, telegram_linked: false }))
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe(messages.uz.staffProfile.linked)
    await wrapper.get('[data-test="unlink"]').trigger('click')
    await wrapper.get('[data-test="unlink-cancel"]').trigger('click')
    expect(fetchFn).not.toHaveBeenCalled()
    await wrapper.get('[data-test="unlink"]').trigger('click')
    await wrapper.get('[data-test="unlink-yes"]').trigger('click')
    await flushPromises()
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/auth/me/telegram')
    expect(init.method).toBe('DELETE')
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe(messages.uz.staffProfile.notLinked)
    expect(wrapper.get('[data-test="unlinked"]').text()).toBe(messages.uz.staffProfile.unlinked)
  })

  it('keeps the linked state when unlinking fails', async () => {
    const { wrapper } = await mountProfile({ ...staffMe, telegram_linked: true }, () => refusal('impersonation.blocked', 403))
    await wrapper.get('[data-test="unlink"]').trigger('click')
    await wrapper.get('[data-test="unlink-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="telegram-status"]').text()).toBe(messages.uz.staffProfile.linked)
    expect(wrapper.get('[data-test="link-error"]').text()).toBe(messages.uz.errors.impersonation.blocked)
    expect(wrapper.find('[data-test="unlink-confirm"]').exists()).toBe(true)
  })
})
