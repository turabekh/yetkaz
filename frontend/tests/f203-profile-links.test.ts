// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar, Screen } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import AdminLayout from '../src/ui/admin/AdminLayout.vue'
import StaffLayout from '../src/ui/staff/StaffLayout.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'

const passthrough = { template: '<div><slot /></div>' }
const blank = { template: '<div />' }

beforeEach(() => vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ available: false }), { status: 200, headers: { 'Content-Type': 'application/json' } }))))
afterEach(() => vi.unstubAllGlobals())

async function mountLayout(layout: object, path: string, roles: string[]) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', store_id: 's1', username: 'sam', roles, locale: 'uz' } as never
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/staff', name: 'staff-home', component: blank },
      { path: '/staff/profile', name: 'staff-profile', component: blank },
      { path: '/admin', name: 'admin-home', component: blank }
    ]
  })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(layout, {
    global: {
      plugins: [pinia, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}], router],
      stubs: {
        'q-layout': passthrough,
        'q-header': passthrough,
        'q-footer': passthrough,
        'q-toolbar': passthrough,
        'q-toolbar-title': passthrough,
        'q-page-container': passthrough,
        'q-icon': true,
        'q-spinner': true,
        'router-view': true
      }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

describe('staff profile link in layout headers', () => {
  it.each([
    ['staff layout', StaffLayout, '/staff', ['picker']],
    ['admin layout', AdminLayout, '/admin', ['owner']]
  ])('the %s header links to the staff profile', async (_name, layout, path, roles) => {
    const { wrapper, router } = await mountLayout(layout, path, roles)
    const link = wrapper.get('[data-test="staff-profile-link"]')
    expect(link.attributes('href')).toBe('/staff/profile')
    expect([messages.uz.staffProfile.open, messages.en.staffProfile.open]).toContain(link.attributes('aria-label'))
    await link.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('staff-profile')
  })
})

describe('staff menu on phones', () => {
  afterEach(() => { Screen.width = 0 })

  it('opens the navigation from the header button and closes it from the backdrop or a destination', async () => {
    Screen.width = 360
    const { wrapper } = await mountLayout(StaffLayout, '/staff', ['picker'])
    const nav = wrapper.get('[data-test="staff-nav"]')
    expect(nav.classes()).not.toContain('staff-nav--open')
    expect(wrapper.find('[data-test="staff-menu-backdrop"]').exists()).toBe(false)
    await wrapper.get('[data-test="staff-menu-toggle"]').trigger('click')
    expect(nav.classes()).toContain('staff-nav--open')
    expect(wrapper.get('[data-test="staff-menu-toggle"]').attributes('aria-expanded')).toBe('true')
    await wrapper.get('[data-test="staff-menu-backdrop"]').trigger('click')
    expect(nav.classes()).not.toContain('staff-nav--open')
    await wrapper.get('[data-test="staff-menu-toggle"]').trigger('click')
    await wrapper.get('[data-test="nav-picking"]').trigger('click')
    expect(nav.classes()).not.toContain('staff-nav--open')
  })

  it('moves language and profile into the menu on phones and keeps them in the header on wide screens', async () => {
    Screen.width = 360
    const phone = await mountLayout(StaffLayout, '/staff', ['picker'])
    expect(phone.wrapper.get('[data-test="staff-nav"]').find('.locale-switch').exists()).toBe(true)
    expect(phone.wrapper.get('[data-test="staff-nav"]').find('[data-test="nav-profile"]').exists()).toBe(true)
    expect(phone.wrapper.findAll('.locale-switch')).toHaveLength(1)
    Screen.width = 1024
    const wide = await mountLayout(StaffLayout, '/staff', ['picker'])
    expect(wide.wrapper.find('[data-test="nav-profile"]').exists()).toBe(false)
    expect(wide.wrapper.findAll('.locale-switch')).toHaveLength(1)
  })
})
