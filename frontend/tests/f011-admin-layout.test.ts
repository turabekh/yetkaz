// @vitest-environment happy-dom
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import AdminLayout from '../src/ui/admin/AdminLayout.vue'
import { messages } from '../src/core/i18n'
import { adminNav, visibleNav } from '../src/core/domain/adminNav'
import { useSessionStore } from '../src/core/stores/session'

const passthrough = { template: '<div><slot /></div>' }

function availabilityFetch(available: boolean) {
  return vi.fn(async () => new Response(JSON.stringify({ available }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
}

beforeEach(() => vi.stubGlobal('fetch', availabilityFetch(false)))
afterEach(() => vi.unstubAllGlobals())

async function mountAt(path: string, roles: string[]) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', store_id: 's1', username: 'sam', roles, locale: 'uz' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: adminNav.map((item) => ({ path: item.to, name: item.name, component: passthrough }))
  })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(AdminLayout, {
    global: {
      plugins: [pinia, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}], router],
      stubs: {
        'q-layout': passthrough,
        'q-header': passthrough,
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
  return wrapper
}

describe('admin layout', () => {
  it('adds Staff to the nav for owners and admins only', () => {
    expect(visibleNav(['owner']).map((item) => item.name)).toContain('admin-staff')
    expect(visibleNav(['admin']).map((item) => item.name)).toContain('admin-staff')
    expect(visibleNav(['operator', 'picker'])).toEqual([])
    expect(visibleNav(null)).toEqual([])
  })

  it('renders the nav for the signed-in roles with translated labels', async () => {
    const wrapper = await mountAt('/admin', ['admin'])
    expect(wrapper.get('[data-test="nav-admin-staff"]').text()).toBe(messages.en.adminNav.staff)
    expect(wrapper.findAll('.admin-nav__item')).toHaveLength(visibleNav(['admin']).length)
  })

  it('shows no nav items to a role without admin access', async () => {
    const wrapper = await mountAt('/admin', ['picker'])
    expect(wrapper.findAll('.admin-nav__item')).toHaveLength(0)
  })

  it('highlights only the current route', async () => {
    const wrapper = await mountAt('/admin/staff', ['owner'])
    const active = wrapper.findAll('.admin-nav__item--active')
    expect(active).toHaveLength(1)
    expect(active[0]?.attributes('data-test')).toBe('nav-admin-staff')
    expect(active[0]?.attributes('aria-current')).toBe('page')
  })

  it('places the nav before the content so it stacks on top at phone width', async () => {
    const wrapper = await mountAt('/admin', ['owner'])
    const shell = wrapper.get('.admin-shell')
    expect(shell.element.children[0]?.classList.contains('admin-nav')).toBe(true)
    expect(shell.element.children[1]?.classList.contains('admin-shell__content')).toBe(true)
    const source = readFileSync(resolve(process.cwd(), 'src/ui/admin/AdminLayout.vue'), 'utf8')
    expect(source).toMatch(/flex: 0 0 220px/)
    expect(source).toMatch(/@media \(max-width: 600px\) \{\s*\.admin-shell \{ flex-direction: column; \}/)
  })
})

describe('admin layout dev entry', () => {
  it.each([
    [true, true],
    [false, false]
  ])('shows Dev in the nav when available is %s', async (available, shown) => {
    vi.stubGlobal('fetch', availabilityFetch(available))
    const wrapper = await mountAt('/admin', ['owner'])
    expect(wrapper.find('[data-test="nav-admin-dev"]').exists()).toBe(shown)
  })
})
