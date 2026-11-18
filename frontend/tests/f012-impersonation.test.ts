// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import type { Component } from 'vue'
import CustomerLayout from '../src/ui/customer/CustomerLayout.vue'
import StaffLayout from '../src/ui/staff/StaffLayout.vue'
import AdminLayout from '../src/ui/admin/AdminLayout.vue'
import ForbiddenPage from '../src/ui/staff/ForbiddenPage.vue'
import LoginPage from '../src/ui/staff/LoginPage.vue'
import { api } from '../src/core/api/client'
import StaffPage from '../src/ui/admin/StaffPage.vue'
import { messages } from '../src/core/i18n'
import type { Me, StaffMember } from '../src/core/api/types'
import { canImpersonate } from '../src/core/domain/staff'
import { bindImpersonationEnded, useSessionStore } from '../src/core/stores/session'

const locales = ['uz', 'ru', 'en'] as const

const passthrough = { template: '<div><slot /></div>' }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function member(overrides: Partial<StaffMember> = {}): StaffMember {
  return {
    id: 'u-ali',
    username: 'ali',
    roles: ['owner'],
    active: true,
    locale: 'uz',
    created_at: '2026-11-18T05:00:00Z',
    updated_at: '2026-11-18T05:06:07Z',
    ...overrides
  }
}

const sam: Me = { id: 'u-sam', store_id: 's1', username: 'sam', roles: ['owner'], locale: 'uz', impersonator: null }
const zaraAsSam: Me = {
  id: 'u-zara',
  store_id: 's1',
  username: 'zara',
  roles: ['picker'],
  locale: 'uz',
  impersonator: { id: 'u-sam', username: 'sam' }
}

const ali = member()
const zara = member({ id: 'u-zara', username: 'zara', roles: ['picker'] })
const omar = member({ id: 'u-omar', username: 'omar', roles: ['admin'] })
const idle = member({ id: 'u-idle', username: 'idle', roles: ['picker'], active: false })
const self = member({ id: 'u-sam', username: 'sam', roles: ['owner'] })

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubFetch(handler: Handler) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => handler(url, init) ?? json({ code: 'internal' }, 500))
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function posted(fetchFn: ReturnType<typeof stubFetch>, url: string): boolean {
  return fetchFn.mock.calls.some(([u, init]) => u === url && init?.method === 'POST')
}

function makeRouter(): Router {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: passthrough },
      { path: '/staff', component: passthrough },
      { path: '/admin', component: passthrough },
      { path: '/admin/staff', component: passthrough },
      { path: '/forbidden', component: passthrough }
    ]
  })
}

const layoutStubs = {
  'q-layout': passthrough,
  'q-header': passthrough,
  'q-toolbar': passthrough,
  'q-toolbar-title': passthrough,
  'q-page-container': passthrough,
  'q-icon': true,
  'q-spinner': true,
  'router-view': true
}

async function mountWith(component: Component, me: Me, start = '/', stubs: Record<string, Component | boolean> = layoutStubs) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = me
  const router = makeRouter()
  await router.push(start)
  await router.isReady()
  const wrapper = mount(component, {
    attachTo: document.body,
    global: {
      plugins: [pinia, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}], router],
      stubs
    }
  })
  await flushPromises()
  return { wrapper, router, session }
}

afterEach(() => {
  api.setOnImpersonationEnded(undefined)
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('impersonation rules', () => {
  const owner = { id: 'u-sam', roles: ['owner'], impersonating: false }
  const admin = { id: 'u-sam', roles: ['admin'], impersonating: false }
  const cases: [string, typeof owner, StaffMember, boolean][] = [
    ['owner views a picker', owner, zara, true],
    ['owner views another owner', owner, ali, true],
    ['admin views an admin', admin, omar, true],
    ['admin never views an owner', admin, ali, false],
    ['nobody views themselves', owner, self, false],
    ['nobody views an inactive user', owner, idle, false],
    ['no nested view while impersonating', { ...owner, impersonating: true }, zara, false],
    ['a picker views nobody', { id: 'u-sam', roles: ['picker'], impersonating: false }, zara, false]
  ]
  it.each(cases)('%s', (_name, actor, target, expected) => {
    expect(canImpersonate(actor, target)).toBe(expected)
  })
})

describe('impersonation banner', () => {
  const layouts: [string, Component, string][] = [
    ['customer', CustomerLayout, '/'],
    ['staff', StaffLayout, '/staff'],
    ['admin', AdminLayout, '/admin']
  ]

  it.each(layouts)('shows in the %s layout while viewing as someone', async (_name, layout, start) => {
    stubFetch(() => undefined)
    const { wrapper } = await mountWith(layout, zaraAsSam, start)
    const banner = wrapper.get('[data-test="impersonation-banner"]')
    expect(banner.attributes('role')).toBe('status')
    const text = wrapper.get('[data-test="impersonation-text"]').text()
    expect(locales.map((code) => messages[code].impersonation.banner.replace('{name}', 'zara'))).toContain(text)
    expect(locales.map((code) => messages[code].impersonation.stop)).toContain(wrapper.get('[data-test="impersonation-stop"]').text())
  })

  it.each(layouts)('is absent in the %s layout without impersonation', async (_name, layout, start) => {
    stubFetch(() => undefined)
    const { wrapper } = await mountWith(layout, sam, start)
    expect(wrapper.find('[data-test="impersonation-banner"]').exists()).toBe(false)
  })

  it('translates the banner with the name in every locale', () => {
    expect(messages.uz.impersonation.banner).toContain('{name}')
    expect(messages.ru.impersonation.banner).toContain('{name}')
    expect(messages.en.impersonation.banner).toContain('{name}')
  })

  it('Stop posts, reloads me, hides the banner and returns to the staff list', async () => {
    const fetchFn = stubFetch((url, init) => {
      if (url === '/api/admin/impersonate/stop' && init?.method === 'POST') return new Response(null, { status: 204 })
      if (url === '/api/auth/me') return json(sam)
      return undefined
    })
    const { wrapper, router } = await mountWith(StaffLayout, zaraAsSam, '/staff')
    await wrapper.get('[data-test="impersonation-stop"]').trigger('click')
    await flushPromises()
    expect(posted(fetchFn, '/api/admin/impersonate/stop')).toBe(true)
    expect(wrapper.find('[data-test="impersonation-banner"]').exists()).toBe(false)
    expect(router.currentRoute.value.path).toBe('/admin/staff')
  })

  it('a failed Stop keeps the banner, shows the reason and stays on the page', async () => {
    stubFetch((url) => {
      if (url === '/api/admin/impersonate/stop') return json({ code: 'internal' }, 500)
      if (url === '/api/auth/me') return json(zaraAsSam)
      return undefined
    })
    const { wrapper, router } = await mountWith(StaffLayout, zaraAsSam, '/staff')
    await wrapper.get('[data-test="impersonation-stop"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="impersonation-banner"]').exists()).toBe(true)
    expect(locales.map((code) => messages[code].errors.internal)).toContain(wrapper.get('[data-test="impersonation-error"]').text())
    expect(router.currentRoute.value.path).toBe('/staff')
  })
})

const pageStubs = { 'q-icon': true, 'q-spinner': true, 'q-page': passthrough }

function rowOf(wrapper: Awaited<ReturnType<typeof mountWith>>['wrapper'], username: string) {
  const found = wrapper.findAll('[data-test="data-row"]').find((r) => r.find(`[data-test="staff-row-${username}"]`).exists())
  if (!found) throw new Error(`row ${username} missing`)
  return found
}

describe('View as on the staff page', () => {
  const items = [ali, idle, omar, self, zara]

  it('shows View as only where the rules allow it for an owner', async () => {
    stubFetch((url) => (url === '/api/admin/staff' ? json({ items }) : undefined))
    const { wrapper } = await mountWith(StaffPage, sam, '/admin/staff', pageStubs)
    const visible = (name: string) => rowOf(wrapper, name).find('[data-test="staff-view-as"]').exists()
    expect(visible('ali')).toBe(true)
    expect(visible('zara')).toBe(true)
    expect(visible('omar')).toBe(true)
    expect(visible('sam')).toBe(false)
    expect(visible('idle')).toBe(false)
  })

  it('hides View as on owner rows for an admin', async () => {
    stubFetch((url) => (url === '/api/admin/staff' ? json({ items }) : undefined))
    const { wrapper } = await mountWith(StaffPage, { ...sam, roles: ['admin'] }, '/admin/staff', pageStubs)
    expect(rowOf(wrapper, 'ali').find('[data-test="staff-view-as"]').exists()).toBe(false)
    expect(rowOf(wrapper, 'omar').find('[data-test="staff-view-as"]').exists()).toBe(true)
  })

  it('posts to the impersonate endpoint, reloads me and goes to the target landing', async () => {
    const fetchFn = stubFetch((url, init) => {
      if (url === '/api/admin/staff') return json({ items })
      if (url === '/api/admin/impersonate/u-zara' && init?.method === 'POST') return json(zara)
      if (url === '/api/auth/me') return json(zaraAsSam)
      return undefined
    })
    const { wrapper, router, session } = await mountWith(StaffPage, sam, '/admin/staff', pageStubs)
    await rowOf(wrapper, 'zara').get('[data-test="staff-view-as"]').trigger('click')
    await flushPromises()
    expect(posted(fetchFn, '/api/admin/impersonate/u-zara')).toBe(true)
    expect(session.impersonator).toEqual({ id: 'u-sam', username: 'sam' })
    expect(router.currentRoute.value.path).toBe('/staff')
  })

  it('lands an admin target on /admin and a target without roles on the shop', async () => {
    const targets: [StaffMember, string[], string][] = [
      [omar, ['admin'], '/admin'],
      [zara, [], '/']
    ]
    for (const [target, roles, landing] of targets) {
      stubFetch((url) => {
        if (url === '/api/admin/staff') return json({ items })
        if (url === `/api/admin/impersonate/${target.id}`) return json(target)
        if (url === '/api/auth/me') return json({ ...zaraAsSam, id: target.id, username: target.username, roles })
        return undefined
      })
      const { wrapper, router } = await mountWith(StaffPage, sam, '/admin/staff', pageStubs)
      await rowOf(wrapper, target.username).get('[data-test="staff-view-as"]').trigger('click')
      await flushPromises()
      expect(router.currentRoute.value.path).toBe(landing)
      wrapper.unmount()
    }
  })

  it('a refused start shows the translated reason and stays on the staff list', async () => {
    stubFetch((url) => {
      if (url === '/api/admin/staff') return json({ items })
      if (url === '/api/admin/impersonate/u-ali') return json({ code: 'impersonation.owner_target' }, 403)
      if (url === '/api/auth/me') return json(sam)
      return undefined
    })
    const { wrapper, router, session } = await mountWith(StaffPage, sam, '/admin/staff', pageStubs)
    await rowOf(wrapper, 'ali').get('[data-test="staff-view-as"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="impersonation-start-error"]').text()).toBe(messages.en.errors.impersonation.owner_target)
    expect(session.impersonator).toBeNull()
    expect(router.currentRoute.value.path).toBe('/admin/staff')
  })

  it('a blocked password reset while impersonating shows the translated reason', async () => {
    stubFetch((url) => {
      if (url === '/api/admin/staff') return json({ items })
      if (url === '/api/admin/staff/u-zara/password') return json({ code: 'impersonation.blocked' }, 403)
      return undefined
    })
    const { wrapper } = await mountWith(StaffPage, { ...zaraAsSam, roles: ['admin'] }, '/admin/staff', pageStubs)
    expect(wrapper.find('[data-test="staff-view-as"]').exists()).toBe(false)
    await rowOf(wrapper, 'zara').get('[data-test="staff-reset-password"]').trigger('click')
    await wrapper.get('[data-test="staff-password"]').setValue('a-long-password-1')
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="staff-action-error"]').text()).toBe(messages.en.errors.impersonation.blocked)
  })
})

function calls(fetchFn: ReturnType<typeof stubFetch>, url: string): number {
  return fetchFn.mock.calls.filter(([u]) => u === url).length
}

describe('impersonation outside the layouts', () => {
  it('shows the banner with a working Stop on /forbidden', async () => {
    const fetchFn = stubFetch((url, init) => {
      if (url === '/api/admin/impersonate/stop' && init?.method === 'POST') return new Response(null, { status: 204 })
      if (url === '/api/auth/me') return json(sam)
      return undefined
    })
    const { wrapper, router } = await mountWith(ForbiddenPage, zaraAsSam, '/forbidden')
    expect(wrapper.find('[data-test="impersonation-banner"]').exists()).toBe(true)
    await wrapper.get('[data-test="impersonation-stop"]').trigger('click')
    await flushPromises()
    expect(posted(fetchFn, '/api/admin/impersonate/stop')).toBe(true)
    expect(wrapper.find('[data-test="impersonation-banner"]').exists()).toBe(false)
    expect(router.currentRoute.value.path).toBe('/admin/staff')
  })

  it('shows the banner on /login while impersonating', async () => {
    stubFetch((url) => (url === '/api/auth/me' ? json(sam) : undefined))
    const { wrapper } = await mountWith(LoginPage, zaraAsSam, '/login')
    expect(wrapper.find('[data-test="impersonation-banner"]').exists()).toBe(true)
  })
})

describe('impersonation ended by the server', () => {
  it('reloads me once, drops the banner and shows a notice without retrying the request', async () => {
    const fetchFn = stubFetch((url) => {
      if (url === '/api/admin/staff') return json({ code: 'impersonation.ended' }, 409)
      if (url === '/api/auth/me') return json(sam)
      return undefined
    })
    const { wrapper, session } = await mountWith(StaffLayout, zaraAsSam, '/staff')
    bindImpersonationEnded()
    await expect(api.listStaff()).rejects.toMatchObject({ code: 'impersonation.ended', status: 409 })
    await flushPromises()
    expect(calls(fetchFn, '/api/auth/me')).toBe(1)
    expect(calls(fetchFn, '/api/admin/staff')).toBe(1)
    expect(session.impersonator).toBeNull()
    expect(session.me?.username).toBe('sam')
    expect(wrapper.find('[data-test="impersonation-banner"]').exists()).toBe(false)
    expect(locales.map((code) => messages[code].impersonation.ended)).toContain(wrapper.get('[data-test="impersonation-notice-text"]').text())
    await wrapper.get('[data-test="impersonation-dismiss"]').trigger('click')
    expect(wrapper.find('[data-test="impersonation-notice"]').exists()).toBe(false)
  })

  it('reloads me once when two requests end at the same time', async () => {
    const fetchFn = stubFetch((url) => {
      if (url === '/api/admin/staff' || url === '/api/admin/flags') return json({ code: 'impersonation.ended' }, 409)
      if (url === '/api/auth/me') return json(sam)
      return undefined
    })
    const { session } = await mountWith(StaffLayout, zaraAsSam, '/staff')
    bindImpersonationEnded()
    await Promise.allSettled([api.listStaff(), api.listAdminFlags()])
    await flushPromises()
    expect(calls(fetchFn, '/api/auth/me')).toBe(1)
    expect(session.impersonator).toBeNull()
  })

  it('loading me through a stale cookie asks once more and stays signed in as the real user', async () => {
    let meCalls = 0
    stubFetch((url) => {
      if (url !== '/api/auth/me') return undefined
      meCalls += 1
      return meCalls === 1 ? json({ code: 'impersonation.ended' }, 409) : json(sam)
    })
    const { session } = await mountWith(StaffLayout, zaraAsSam, '/staff')
    bindImpersonationEnded()
    await session.loadMe()
    await flushPromises()
    expect(session.status).toBe('signed_in')
    expect(session.impersonator).toBeNull()
    expect(session.impersonationNotice).toBe('impersonation.ended')
  })

  it('translates the ended notice in every locale', () => {
    for (const code of locales) {
      expect(messages[code].impersonation.ended).not.toBe('')
      expect(messages[code].errors.impersonation.ended).not.toBe('')
    }
    expect(messages.uz.impersonation.ended).toContain('ʻ')
  })
})

describe('session lost while impersonating', () => {
  it('clears the impersonator and hides the banner', async () => {
    stubFetch(() => undefined)
    const { wrapper, session } = await mountWith(StaffLayout, zaraAsSam, '/staff')
    expect(session.sessionLost()).toBe(true)
    await flushPromises()
    expect(session.impersonator).toBeNull()
    expect(wrapper.find('[data-test="impersonation-banner"]').exists()).toBe(false)
  })
})
