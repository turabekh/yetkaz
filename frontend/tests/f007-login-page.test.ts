// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import LoginPage from '../src/ui/staff/LoginPage.vue'
import { defaultLocale, fallbackLocale, messages } from '../src/core/i18n'

const blank = { template: '<div />' }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

async function mountAt(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: blank },
      { path: '/account/sign-in', component: blank },
      { path: '/account/register', component: blank },
      { path: '/login', component: LoginPage },
      { path: '/admin', component: blank },
      { path: '/staff', component: blank },
      { path: '/staff/picking', component: blank }
    ]
  })
  await router.push(path)
  const wrapper = mount(LoginPage, {
    global: {
      plugins: [createPinia(), createI18n({ legacy: false, locale: defaultLocale, fallbackLocale, messages }), [Quasar, {}], router],
      stubs: { 'q-icon': true, 'q-spinner': true }
    }
  })
  return { wrapper, router }
}

async function submit(wrapper: Awaited<ReturnType<typeof mountAt>>['wrapper'], password: string) {
  await wrapper.get('[data-test="username"]').setValue('ali')
  await wrapper.get('[data-test="password"]').setValue(password)
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

describe('login page', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.stubGlobal('fetch', vi.fn(async () => json({ code: 'auth.not_signed_in' }, 401)))
  })
  afterEach(() => vi.unstubAllGlobals())

  it('labels both fields and starts in Uzbek with uz/ru choices', async () => {
    const { wrapper } = await mountAt('/login')
    expect(wrapper.text()).toContain(messages.uz.auth.username)
    expect(wrapper.text()).toContain(messages.uz.auth.password)
    expect(wrapper.get('[data-test="password"]').attributes('type')).toBe('password')
    expect(wrapper.findAll('[data-locale]').map((b) => b.attributes('data-locale'))).toEqual(['uz', 'ru'])
  })

  it('submits to the store and redirects to a safe next', async () => {
    const fetchFn = vi.fn(async () => json({ id: 'u1', store_id: 's1', username: 'ali', roles: ['picker'], locale: 'uz' }))
    vi.stubGlobal('fetch', fetchFn)
    const { wrapper, router } = await mountAt('/login?next=/staff/picking')

    await submit(wrapper, 'correct-horse-battery')

    expect(fetchFn).toHaveBeenCalledWith('/api/auth/login', expect.objectContaining({ method: 'POST' }))
    expect(router.currentRoute.value.fullPath).toBe('/staff/picking')
  })

  it('ignores an off-site next and lands on the role default', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ id: 'u1', store_id: 's1', username: 'ali', roles: ['owner'], locale: 'uz' })))
    const { wrapper, router } = await mountAt('/login?next=//evil.example')

    await submit(wrapper, 'correct-horse-battery')

    expect(router.currentRoute.value.fullPath).toBe('/admin')
  })

  it('shows the translated message for a wrong password and stays on the page', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ code: 'auth.invalid_credentials', message: 'x', fields: null }, 401)))
    const { wrapper, router } = await mountAt('/login?next=/admin')

    await submit(wrapper, 'wrong-password')

    expect(wrapper.get('[data-test="login-error"]').text()).toBe(messages.uz.errors.auth.invalid_credentials)
    expect(router.currentRoute.value.path).toBe('/login')
  })

  it('switches the error message with the language', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ code: 'auth.invalid_credentials' }, 401)))
    const { wrapper } = await mountAt('/login')

    await submit(wrapper, 'wrong-password')
    await wrapper.get('[data-locale="ru"]').trigger('click')

    expect(wrapper.get('[data-test="login-error"]').text()).toBe(messages.ru.errors.auth.invalid_credentials)
  })

  it('shows the translated throttling message on 429 without a refresh', async () => {
    const fetchFn = vi.fn(async () => json({ code: 'auth.too_many_attempts', message: 'x', fields: null }, 429))
    vi.stubGlobal('fetch', fetchFn)
    const { wrapper, router } = await mountAt('/login')

    await submit(wrapper, 'wrong-password')

    expect(wrapper.get('[data-test="login-error"]').text()).toBe(messages.uz.errors.auth.too_many_attempts)
    const urls = fetchFn.mock.calls.map((call) => String((call as unknown[])[0]))
    expect(urls.filter((url) => url.endsWith('/api/auth/login'))).toHaveLength(1)
    expect(urls.some((url) => url.endsWith('/api/auth/refresh'))).toBe(false)
    expect(router.currentRoute.value.path).toBe('/login')
  })
})
