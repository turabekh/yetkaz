// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter, type RouteRecordRaw } from 'vue-router'
import type { Component } from 'vue'
import SignInPage from '../src/ui/customer/account/SignInPage.vue'
import RegisterPage from '../src/ui/customer/account/RegisterPage.vue'
import AccountPage from '../src/ui/customer/account/AccountPage.vue'
import CustomerLayout from '../src/ui/customer/CustomerLayout.vue'
import LoginPage from '../src/ui/staff/LoginPage.vue'
import { routes } from '../src/router/routes'
import { installGuards } from '../src/router/guards'
import { defaultLocale, fallbackLocale, messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { useLocaleStore } from '../src/core/stores/locale'

const blank = { template: '<div />' }
const customerMe = { id: 'c1', store_id: 's1', username: null, phone: '+998901234567', full_name: 'Zara', roles: ['customer'], locale: 'ru', impersonator: null }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function refusal(code: string, status: number) {
  return json({ code, message: 'x', fields: null }, status)
}

async function mountPage(page: Component, path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: blank },
      { path: '/account', component: blank },
      { path: '/account/sign-in', component: blank },
      { path: '/account/register', component: blank },
      { path: '/login', component: blank },
      { path: '/staff', component: blank }
    ]
  })
  await router.push(path)
  const i18n = createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages })
  const wrapper = mount(page, {
    global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs: { 'q-icon': true, 'q-spinner': true } }
  })
  return { wrapper, router, i18n }
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('customer sign-in page', () => {
  it('signs in with the canonical phone, applies the account language and follows a safe next', async () => {
    const fetchFn = vi.fn(async () => json(customerMe))
    vi.stubGlobal('fetch', fetchFn)
    const { wrapper, router } = await mountPage(SignInPage, '/account/sign-in?next=/account')
    expect(wrapper.get('[data-test="phone-prefix"]').text()).toBe('+998')
    expect(wrapper.get('[data-test="register-link"]').attributes('href')).toContain('/account/register')
    await wrapper.get('[data-test="phone"]').setValue('901234567')
    expect((wrapper.get('[data-test="phone"]').element as HTMLInputElement).value).toBe('90 123 45 67')
    await wrapper.get('[data-test="password"]').setValue('long-enough')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/auth/customer/login')
    expect(JSON.parse(String(init.body))).toEqual({ phone: '+998901234567', password: 'long-enough' })
    expect(router.currentRoute.value.fullPath).toBe('/account')
    expect(useLocaleStore().locale).toBe('ru')
  })

  it.each([
    ['auth.invalid_credentials', 401, messages.uz.errors.account.invalid_credentials],
    ['auth.too_many_attempts', 429, messages.uz.errors.auth.too_many_attempts]
  ])('shows %s and stays on the page', async (code, status, text) => {
    vi.stubGlobal('fetch', vi.fn(async () => refusal(code, status)))
    const { wrapper, router } = await mountPage(SignInPage, '/account/sign-in')
    await wrapper.get('[data-test="phone"]').setValue('90 123 45 67')
    await wrapper.get('[data-test="password"]').setValue('wrong-pass')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="account-error"]').text()).toContain(text)
    expect(router.currentRoute.value.path).toBe('/account/sign-in')
    expect(useSessionStore().status).not.toBe('signed_in')
  })
})

describe('customer register page', () => {
  async function fill(wrapper: Awaited<ReturnType<typeof mountPage>>['wrapper']) {
    await wrapper.get('[data-test="full-name"]').setValue('Zara')
    await wrapper.get('[data-test="phone"]').setValue('+998 90 123 45 67')
    await wrapper.get('[data-test="password"]').setValue('long-enough')
    await wrapper.get('[data-test="language"]').setValue('ru')
  }

  it('toggles the password visibility', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => refusal('auth.not_signed_in', 401)))
    const { wrapper } = await mountPage(RegisterPage, '/account/register')
    expect(wrapper.get('[data-test="password"]').attributes('type')).toBe('password')
    await wrapper.get('[data-test="toggle-password"]').trigger('click')
    expect(wrapper.get('[data-test="password"]').attributes('type')).toBe('text')
    expect(wrapper.findAll('[data-test="language"] option').map((o) => o.attributes('value'))).toEqual(['uz', 'ru'])
    expect(wrapper.find('[data-test="register-why"]').exists()).toBe(false)
  })

  it('explains why the phone is needed when the customer comes from the cart', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => refusal('auth.not_signed_in', 401)))
    const { wrapper } = await mountPage(RegisterPage, '/account/register?next=/cart')
    expect(wrapper.get('[data-test="register-why"]').text()).toContain('telefon raqamingiz kerak')
    expect(wrapper.get('[data-test="sign-in-link"], a[href*="sign-in"]').attributes('href')).toContain('next=/cart')
  })

  it('registers with the canonical phone and lands on the shop', async () => {
    const fetchFn = vi.fn(async () => json(customerMe, 201))
    vi.stubGlobal('fetch', fetchFn)
    const { wrapper, router } = await mountPage(RegisterPage, '/account/register?next=/admin')
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/auth/customer/register')
    expect(JSON.parse(String(init.body))).toEqual({ phone: '+998901234567', password: 'long-enough', full_name: 'Zara', locale: 'ru' })
    expect(router.currentRoute.value.fullPath).toBe('/')
    expect(useLocaleStore().locale).toBe('ru')
  })

  it.each([
    ['account.phone_taken', 409, messages.uz.errors.account.phone_taken],
    ['account.phone_invalid', 422, messages.uz.errors.account.phone_invalid],
    ['account.password_weak', 422, messages.uz.errors.account.password_weak],
    ['auth.too_many_attempts', 429, messages.uz.errors.auth.too_many_attempts]
  ])('shows %s after a refused registration', async (code, status, text) => {
    vi.stubGlobal('fetch', vi.fn(async () => refusal(code, status)))
    const { wrapper, router } = await mountPage(RegisterPage, '/account/register')
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="account-error"]').text()).toContain(text)
    expect(router.currentRoute.value.path).toBe('/account/register')
    expect(useSessionStore().status).not.toBe('signed_in')
  })
})

describe('customer phone field', () => {
  it.each([
    ['0901234567', '90 123 45 67'],
    ['9012345678', '90 123 45 67'],
    ['+998 90 123 45 67', '90 123 45 67'],
    ['998901234567', '90 123 45 67']
  ])('accepts %s as a complete number without an error', async (pasted, shown) => {
    const fetchFn = vi.fn(async () => json(customerMe, 201))
    vi.stubGlobal('fetch', fetchFn)
    const { wrapper } = await mountPage(RegisterPage, '/account/register')
    await wrapper.get('[data-test="full-name"]').setValue('Zara')
    await wrapper.get('[data-test="password"]').setValue('sam123')
    await wrapper.get('[data-test="phone"]').setValue(pasted)
    expect((wrapper.get('[data-test="phone"]').element as HTMLInputElement).value).toBe(shown)
    expect(wrapper.find('[data-test="phone-complete"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="phone-left"]').exists()).toBe(false)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(fetchFn).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-test="account-missing"]').exists()).toBe(false)
  })

  it('counts down the missing digits while the number is typed', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(customerMe, 201)))
    const { wrapper } = await mountPage(RegisterPage, '/account/register')
    expect(wrapper.find('[data-test="phone-left"]').exists()).toBe(false)
    await wrapper.get('[data-test="phone"]').setValue('90123')
    expect(wrapper.get('[data-test="phone-left"]').text()).toBe('Yana 4 ta raqam')
    expect(wrapper.find('[data-test="phone-complete"]').exists()).toBe(false)
    await wrapper.get('[data-test="phone"]').setValue('90123456')
    expect(wrapper.get('[data-test="phone-left"]').text()).toBe('Yana 1 ta raqam')
  })

  it('keeps the register button active and names each missing field in turn', async () => {
    const fetchFn = vi.fn(async () => json(customerMe, 201))
    vi.stubGlobal('fetch', fetchFn)
    const { wrapper } = await mountPage(RegisterPage, '/account/register')
    expect(wrapper.get('[data-test="submit"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[data-test="account-missing"]').text()).toContain('Ismingizni yozing')
    await wrapper.get('[data-test="full-name"]').setValue('Zara')
    expect(wrapper.get('[data-test="account-missing"]').text()).toContain('Telefon raqamingizni')
    await wrapper.get('[data-test="phone"]').setValue('901234567')
    expect(wrapper.get('[data-test="account-missing"]').text()).toContain('kamida 6 belgi')
    await wrapper.get('[data-test="password"]').setValue('12345')
    expect(wrapper.get('[data-test="account-missing"]').text()).toContain('kamida 6 belgi')
    await wrapper.get('[data-test="password"]').setValue('123456')
    expect(wrapper.find('[data-test="account-missing"]').exists()).toBe(false)
    expect(fetchFn).not.toHaveBeenCalled()
  })

  it('names the unfinished phone on the sign-in page too', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json(customerMe)))
    const { wrapper } = await mountPage(SignInPage, '/account/sign-in')
    await wrapper.get('[data-test="phone"]').setValue('90123')
    await wrapper.get('[data-test="password"]').setValue('long-enough')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[data-test="account-missing"]').text()).toContain('Telefon raqamingizni toʻliq kiriting')
    await wrapper.get('[data-test="phone"]').setValue('901234567')
    await wrapper.get('[data-test="password"]').setValue('')
    expect(wrapper.get('[data-test="account-missing"]').text()).toContain('Parolingizni kiriting')
  })
})

describe('customer account page', () => {
  async function mountSignedIn(fetchFn: ReturnType<typeof vi.fn>) {
    vi.stubGlobal('fetch', fetchFn)
    const pinia = createPinia()
    setActivePinia(pinia)
    const session = useSessionStore()
    session.me = { ...customerMe, locale: 'uz' }
    session.status = 'signed_in'
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: blank }, { path: '/account', component: blank }] })
    await router.push('/account')
    const i18n = createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages })
    const wrapper = mount(AccountPage, { global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs: { 'q-icon': true, 'q-spinner': true } } })
    return { wrapper, router }
  }

  it('shows the phone read-only and saves name and language, switching the surface locale', async () => {
    const fetchFn = vi.fn(async () => json({ ...customerMe, full_name: 'Zara A', locale: 'ru' }))
    const { wrapper } = await mountSignedIn(fetchFn)
    expect(wrapper.get('[data-test="phone"]').text()).toBe('+998 90 123 45 67')
    expect(wrapper.find('input[name="phone"]').exists()).toBe(false)
    expect((wrapper.get('[data-test="full-name"]').element as HTMLInputElement).value).toBe('Zara')
    await wrapper.get('[data-test="full-name"]').setValue('Zara A')
    await wrapper.get('[data-test="language"]').setValue('ru')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/auth/me/profile')
    expect(init.method).toBe('PATCH')
    expect(JSON.parse(String(init.body))).toEqual({ full_name: 'Zara A', locale: 'ru' })
    expect(useLocaleStore().locale).toBe('ru')
    expect(wrapper.get('[data-test="account-saved"]').text()).toContain(messages.uz.account.saved)
  })

  it('resets the language select to the server value after a failed save', async () => {
    const { wrapper } = await mountSignedIn(vi.fn(async () => refusal('validation.failed', 422)))
    await wrapper.get('[data-test="language"]').setValue('ru')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect((wrapper.get('[data-test="language"]').element as HTMLSelectElement).value).toBe('uz')
    expect(useLocaleStore().locale).toBe('uz')
    expect(wrapper.get('[data-test="account-error"]').text()).toContain(messages.uz.errors.validation.failed)
  })

  it('does not show the previous customer profile error to the next customer', async () => {
    const responses = [
      refusal('validation.failed', 422),
      new Response(null, { status: 204 }),
      json({ ...customerMe, id: 'c2', full_name: 'Sam', locale: 'uz' })
    ]
    const { wrapper } = await mountSignedIn(vi.fn(async () => responses.shift() as Response))
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="account-error"]').exists()).toBe(true)
    await wrapper.get('[data-test="sign-out"]').trigger('click')
    await flushPromises()
    await useSessionStore().loginCustomer({ phone: '901234567', password: 'long-enough' })
    await flushPromises()
    expect(useSessionStore().me?.full_name).toBe('Sam')
    expect(wrapper.find('[data-test="account-error"]').exists()).toBe(false)
  })

  it('signs out and returns to the shop', async () => {
    const { wrapper, router } = await mountSignedIn(vi.fn(async () => new Response(null, { status: 204 })))
    await wrapper.get('[data-test="sign-out"]').trigger('click')
    await flushPromises()
    expect(useSessionStore().status).toBe('signed_out')
    expect(router.currentRoute.value.path).toBe('/')
  })
})

describe('customer header', () => {
  async function mountLayout(me: unknown, path = '/') {
    vi.stubGlobal('fetch', vi.fn(async () => (me ? json(me) : refusal('auth.not_signed_in', 401))))
    const { wrapper } = await mountPage(CustomerLayout, path)
    await flushPromises()
    return wrapper
  }

  it('keeps Kirish and the profile link in the header on pages without the bottom navigation', async () => {
    const guest = await mountLayout(null, '/staff')
    expect(guest.get('[data-test="sign-in-link"]').text()).toContain(messages.uz.account.signIn)
    expect(guest.find('[data-test="profile-link"]').exists()).toBe(false)
    const customer = await mountLayout(customerMe, '/staff')
    expect(customer.get('[data-test="profile-link"]').attributes('href')).toBe('/account')
    expect(customer.find('[data-test="sign-in-link"]').exists()).toBe(false)
  })

  it('leaves sign-in to the bottom navigation when signed out', async () => {
    const wrapper = await mountLayout(null)
    expect(wrapper.find('[data-test="sign-in-link"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="profile-link"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="locale-toggle"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="locale-toggle"]').text()).toBe('RU')
  })

  it('leaves the profile to the bottom navigation for a signed-in customer', async () => {
    const wrapper = await mountLayout(customerMe)
    expect(wrapper.find('[data-test="profile-link"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="sign-in-link"]').exists()).toBe(false)
  })
})

describe('customer session on staff surfaces', () => {
  function withBlank(records: RouteRecordRaw[]): RouteRecordRaw[] {
    return records.map((record) =>
      'redirect' in record && record.redirect
        ? record
        : ({ ...record, component: blank, children: record.children ? withBlank(record.children) : [] } as RouteRecordRaw)
    )
  }

  async function visit(path: string, me: unknown) {
    setActivePinia(createPinia())
    vi.stubGlobal('fetch', vi.fn(async () => (me ? json(me) : refusal('auth.not_signed_in', 401))))
    const router = createRouter({ history: createMemoryHistory(), routes: withBlank(routes) })
    installGuards(router)
    await router.push(path)
    return router.currentRoute.value
  }

  it.each(['/admin', '/staff', '/admin/staff', '/staff/quick-sell'])('a customer visiting %s gets the forbidden page', async (path) => {
    const route = await visit(path, customerMe)
    expect(route.path).toBe('/forbidden')
    expect(route.query.from).toBe(path)
  })

  it('signed out on /account goes to the customer sign-in with next', async () => {
    const route = await visit('/account', null)
    expect(route.path).toBe('/account/sign-in')
    expect(route.query.next).toBe('/account')
  })

  it('a customer may open /account and staff may not', async () => {
    expect((await visit('/account', customerMe)).path).toBe('/account')
    expect((await visit('/account', { ...customerMe, roles: ['picker'], username: 'ali' })).path).toBe('/forbidden')
  })

  it('the staff login page shows the backend refusal for a customer account', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => refusal('auth.invalid_credentials', 401)))
    const { wrapper, router } = await mountPage(LoginPage, '/login')
    await wrapper.get('[data-test="username"]').setValue('+998901234567')
    await wrapper.get('[data-test="password"]').setValue('long-enough')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="login-error"]').text()).toContain(messages.uz.errors.auth.invalid_credentials)
    expect(router.currentRoute.value.path).toBe('/login')
  })
})
