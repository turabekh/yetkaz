// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import LoginPage from '../src/ui/staff/LoginPage.vue'
import { defaultLocale, fallbackLocale, messages } from '../src/core/i18n'
import { looksLikePhone } from '../src/core/domain/phone'

const blank = { template: '<div />' }

async function mountLogin() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: blank },
      { path: '/login', component: LoginPage },
      { path: '/account/sign-in', component: blank },
      { path: '/account/register', component: blank },
      { path: '/admin', component: blank }
    ]
  })
  await router.push('/login?next=/admin/orders')
  const wrapper = mount(LoginPage, {
    global: {
      plugins: [createPinia(), createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages }), [Quasar, {}], router],
      stubs: { 'q-icon': true, 'q-spinner': true }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

describe('looksLikePhone', () => {
  it.each(['99 999 99 99', '+998 90 123 45 67', '(90) 123-45-67', '901234567'])('treats %s as a phone', (raw) => {
    expect(looksLikePhone(raw)).toBe(true)
  })

  it.each(['owner', 'demo.picker', 'ali99', '12345', '', '   '])('does not treat %s as a phone', (raw) => {
    expect(looksLikePhone(raw)).toBe(false)
  })
})

describe('staff login usability', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ code: 'auth.not_signed_in' }), { status: 401, headers: { 'Content-Type': 'application/json' } })))
  })
  afterEach(() => vi.unstubAllGlobals())

  it('brand links to the home page', async () => {
    const { wrapper, router } = await mountLogin()
    const link = wrapper.get('[data-test="home-link"]')
    expect(link.attributes('href')).toBe('/')
    expect(link.text()).toBe(messages.uz.app.name)
    await link.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/')
  })

  it('toggles password visibility with an accessible label', async () => {
    const { wrapper } = await mountLogin()
    const input = wrapper.get('[data-test="password"]')
    const toggle = wrapper.get('[data-test="toggle-password"]')
    expect(input.attributes('type')).toBe('password')
    expect(toggle.attributes('aria-label')).toBe(messages.uz.auth.showPassword)
    await toggle.trigger('click')
    expect(input.attributes('type')).toBe('text')
    expect(toggle.attributes('aria-pressed')).toBe('true')
    expect(toggle.attributes('aria-label')).toBe(messages.uz.auth.hidePassword)
    await toggle.trigger('click')
    expect(input.attributes('type')).toBe('password')
  })

  it('offers customer sign-in and registration without carrying the staff next', async () => {
    const { wrapper } = await mountLogin()
    expect(wrapper.get('[data-test="customer-links"]').text()).toContain(messages.uz.auth.customerPrompt)
    expect(wrapper.get('[data-test="customer-sign-in-link"]').attributes('href')).toBe('/account/sign-in')
    expect(wrapper.get('[data-test="customer-register-link"]').attributes('href')).toBe('/account/register')
  })

  it('shows the customer hint only when the login looks like a phone number', async () => {
    const { wrapper } = await mountLogin()
    await wrapper.get('[data-test="username"]').setValue('demo.picker')
    expect(wrapper.find('[data-test="phone-hint"]').exists()).toBe(false)
    await wrapper.get('[data-test="username"]').setValue('99 999 99 99')
    expect(wrapper.get('[data-test="phone-hint"]').text()).toContain(messages.uz.auth.phoneHint)
    expect(wrapper.get('[data-test="phone-hint-link"]').attributes('href')).toBe('/account/sign-in')
  })

  it('has the new texts in Russian too', () => {
    for (const key of ['home', 'showPassword', 'hidePassword', 'customerPrompt', 'customerSignIn', 'customerRegister', 'phoneHint'] as const) {
      expect(messages.ru.auth[key]).toBeTruthy()
      expect(messages.ru.auth[key]).not.toBe(messages.uz.auth[key])
    }
  })
})
