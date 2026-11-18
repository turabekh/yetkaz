// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import StaffPage from '../src/ui/admin/StaffPage.vue'
import { messages } from '../src/core/i18n'
import type { Role, StaffMember } from '../src/core/api/types'
import { useSessionStore } from '../src/core/stores/session'
import { assignableRoles, canManage, orderRoles } from '../src/core/domain/staff'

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

const ali = member()
const zara = member({ id: 'u-zara', username: 'zara', roles: ['picker'] })

type Handler = (url: string, init?: RequestInit) => Response

function stubApi(items: StaffMember[], handler: Handler = () => json({}, 500)) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/admin/staff' && (!init?.method || init.method === 'GET')) return json({ items })
    return handler(url, init)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

async function mountPage(actorRoles: Role[] = ['owner'], locale = 'en') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u-actor', store_id: 's1', username: 'sam', roles: actorRoles, locale: 'uz' }
  const wrapper = mount(StaffPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

type Wrapper = Awaited<ReturnType<typeof mountPage>>

function rowOf(wrapper: Wrapper, username: string) {
  const rows = wrapper.findAll('[data-test="data-row"]')
  const found = rows.find((r) => r.find(`[data-test="staff-row-${username}"]`).exists())
  if (!found) throw new Error(`row ${username} missing`)
  return found
}

function bodyOf(fetchFn: ReturnType<typeof stubApi>, url: string): unknown {
  const call = fetchFn.mock.calls.find(([u, init]) => u === url && init?.method && init.method !== 'GET')
  return call ? JSON.parse(String(call[1]?.body)) : undefined
}

describe('staff domain', () => {
  it('hides the owner role from admins and keeps canonical order', () => {
    expect(assignableRoles(['admin'])).not.toContain('owner')
    expect(assignableRoles(['owner'])).toContain('owner')
    expect(orderRoles(['cashier', 'admin', 'picker'])).toEqual(['admin', 'picker', 'cashier'])
  })

  it('lets admins manage only non-owners', () => {
    expect(canManage(['admin'], ali)).toBe(false)
    expect(canManage(['admin'], zara)).toBe(true)
    expect(canManage(['owner'], ali)).toBe(true)
    expect(canManage(['operator'], zara)).toBe(false)
  })
})

describe('staff page', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('lists staff with translated roles, status in words and last change in Tashkent time', async () => {
    stubApi([ali, member({ ...zara, active: false })])
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="page-title"]').text()).toBe('Staff')
    expect(rowOf(wrapper, 'ali').get('[data-test="staff-roles"]').text()).toBe('Owner')
    expect(rowOf(wrapper, 'ali').get('[data-test="staff-status"]').text()).toBe('Active')
    expect(rowOf(wrapper, 'zara').get('[data-test="staff-status"]').text()).toBe('Inactive')
    expect(rowOf(wrapper, 'ali').text()).toContain('18/11/2026, 10:06:07')
  })

  it('creates a staff member with the posted body and shows the new row', async () => {
    const sam = member({ id: 'u-sam', username: 'sam2', roles: ['operator', 'picker'], locale: 'ru' })
    const fetchFn = stubApi([ali], (url) => (url === '/api/admin/staff' ? json(sam, 201) : json({}, 500)))
    const wrapper = await mountPage()
    await wrapper.get('[data-test="staff-add"]').trigger('click')
    await wrapper.get('[data-test="staff-username"]').setValue('  Sam2 ')
    await wrapper.get('[data-test="staff-password"]').setValue('long-enough-pass')
    await wrapper.get('[data-test="staff-role-picker"]').setValue(true)
    await wrapper.get('[data-test="staff-role-operator"]').setValue(true)
    await wrapper.get('[data-test="staff-locale"]').setValue('ru')
    expect(wrapper.text()).toContain('At least 12 characters')
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()

    expect(bodyOf(fetchFn, '/api/admin/staff')).toEqual({
      username: 'Sam2',
      password: 'long-enough-pass',
      roles: ['operator', 'picker'],
      locale: 'ru'
    })
    expect(rowOf(wrapper, 'sam2').get('[data-test="staff-roles"]').text()).toContain('Operator')
    expect(wrapper.find('[data-test="staff-panel"]').exists()).toBe(false)
  })

  it.each([
    ['en', 'This username is already taken. Choose another.'],
    ['uz', 'Bu login band. Boshqasini tanlang.'],
    ['ru', 'Этот логин уже занят. Выберите другой.']
  ])('shows a taken username error in %s and keeps the form open', async (locale, text) => {
    stubApi([ali], () => json({ code: 'staff.username_taken', message: 'x', fields: { username: 'taken' } }, 409))
    const wrapper = await mountPage(['owner'], locale)
    await wrapper.get('[data-test="staff-add"]').trigger('click')
    await wrapper.get('[data-test="staff-username"]').setValue('ali')
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="staff-action-error"]').text()).toBe(text)
    expect(wrapper.findAll('[data-test="data-row"]')).toHaveLength(1)
  })

  it('edits roles with PUT', async () => {
    const fetchFn = stubApi([ali, zara], () => json({ ...zara, roles: ['picker', 'courier'] }))
    const wrapper = await mountPage()
    await rowOf(wrapper, 'zara').get('[data-test="staff-edit-roles"]').trigger('click')
    await wrapper.get('[data-test="staff-role-courier"]').setValue(true)
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()
    const put = fetchFn.mock.calls.find(([, init]) => init?.method === 'PUT')
    expect(put?.[0]).toBe('/api/admin/staff/u-zara/roles')
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ roles: ['picker', 'courier'] })
    expect(rowOf(wrapper, 'zara').get('[data-test="staff-roles"]').text()).toContain('Courier')
  })

  it('resets a password with POST', async () => {
    const fetchFn = stubApi([zara], () => json(zara))
    const wrapper = await mountPage()
    await rowOf(wrapper, 'zara').get('[data-test="staff-reset-password"]').trigger('click')
    await wrapper.get('[data-test="staff-password"]').setValue('another-long-pass')
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()
    expect(bodyOf(fetchFn, '/api/admin/staff/u-zara/password')).toEqual({ password: 'another-long-pass' })
    expect(rowOf(wrapper, 'zara').find('[data-test="staff-saved"]').exists()).toBe(true)
  })

  it('deactivates only after confirm and shows the row inactive', async () => {
    const fetchFn = stubApi([zara], () => json({ ...zara, active: false }))
    const wrapper = await mountPage()
    await rowOf(wrapper, 'zara').get('[data-test="staff-deactivate"]').trigger('click')
    expect(fetchFn.mock.calls.some(([u]) => u === '/api/admin/staff/u-zara/deactivate')).toBe(false)
    expect(wrapper.get('[data-test="staff-panel-title"]').text()).toContain('Deactivate zara?')
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()
    const post = fetchFn.mock.calls.find(([u]) => u === '/api/admin/staff/u-zara/deactivate')
    expect(post?.[1]?.method).toBe('POST')
    expect(rowOf(wrapper, 'zara').get('[data-test="staff-status"]').text()).toBe('Inactive')
    expect(rowOf(wrapper, 'zara').find('[data-test="staff-activate"]').exists()).toBe(true)
  })

  it('shows the last owner error translated and leaves the row unchanged', async () => {
    stubApi([ali], () => json({ code: 'staff.last_owner', message: 'x', fields: null }, 409))
    const wrapper = await mountPage(['owner'], 'uz')
    await rowOf(wrapper, 'ali').get('[data-test="staff-deactivate"]').trigger('click')
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="staff-action-error"]').text()).toBe('Doʻkonda kamida bitta faol ega qolishi kerak.')
    expect(rowOf(wrapper, 'ali').get('[data-test="staff-status"]').text()).toBe('Faol')
  })

  it('hides the owner option and owner row actions from admins', async () => {
    stubApi([ali, zara])
    const wrapper = await mountPage(['admin'])
    expect(wrapper.find('[data-test="staff-actions-ali"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="staff-actions-zara"]').exists()).toBe(true)
    await wrapper.get('[data-test="staff-add"]').trigger('click')
    expect(wrapper.find('[data-test="staff-role-owner"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="staff-role-admin"]').exists()).toBe(true)
  })

  it('shows the owner option to owners', async () => {
    stubApi([ali])
    const wrapper = await mountPage(['owner'])
    await wrapper.get('[data-test="staff-add"]').trigger('click')
    expect(wrapper.find('[data-test="staff-role-owner"]').exists()).toBe(true)
  })

  it('moves focus to the panel heading on open and back to the opener on cancel', async () => {
    stubApi([ali, zara])
    const wrapper = await mountPage()
    const opener = rowOf(wrapper, 'zara').get('[data-test="staff-edit-roles"]')
    ;(opener.element as HTMLElement).focus()
    await opener.trigger('click')
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.get('[data-test="staff-panel-title"]').element)
    await wrapper.get('[data-test="staff-cancel"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="staff-panel"]').exists()).toBe(false)
    expect(document.activeElement).toBe(opener.element)
  })

  it('returns focus to the opener after a successful save and announces it', async () => {
    stubApi([zara], () => json(zara))
    const wrapper = await mountPage()
    const opener = rowOf(wrapper, 'zara').get('[data-test="staff-reset-password"]')
    ;(opener.element as HTMLElement).focus()
    await opener.trigger('click')
    await flushPromises()
    await wrapper.get('[data-test="staff-password"]').setValue('another-long-pass')
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()
    expect(document.activeElement).toBe(opener.element)
    const live = wrapper.get('[data-test="staff-live"]')
    expect(live.attributes('role')).toBe('status')
    expect(live.text()).toBe('Saved')
  })

  it('hides deactivate on the signed-in user row', async () => {
    stubApi([member({ id: 'u-actor', username: 'sam' }), zara])
    const wrapper = await mountPage()
    expect(rowOf(wrapper, 'sam').find('[data-test="staff-deactivate"]').exists()).toBe(false)
    expect(rowOf(wrapper, 'sam').find('[data-test="staff-edit-roles"]').exists()).toBe(true)
    expect(rowOf(wrapper, 'zara').find('[data-test="staff-deactivate"]').exists()).toBe(true)
  })

  it('links the password hint and field errors to their inputs', async () => {
    stubApi([ali], () => json({ code: 'staff.username_taken', message: 'x', fields: { username: 'taken' } }, 409))
    const wrapper = await mountPage()
    await wrapper.get('[data-test="staff-add"]').trigger('click')
    expect(wrapper.get('[data-test="staff-password"]').attributes('aria-describedby')).toBe('staff-password-hint')
    expect(wrapper.find('#staff-password-hint').exists()).toBe(true)
    expect(wrapper.get('[data-test="staff-username"]').attributes('aria-describedby')).toBeUndefined()
    await wrapper.get('[data-test="staff-panel"]').trigger('submit')
    await flushPromises()
    const input = wrapper.get('[data-test="staff-username"]')
    expect(input.attributes('aria-describedby')).toBe('staff-username-error')
    expect(input.attributes('aria-invalid')).toBe('true')
    expect(wrapper.find('#staff-username-error').exists()).toBe(true)
  })

  it.each([
    ['en', 'owner or admin role', '15 minutes'],
    ['uz', 'ega yoki admin', '15 daqiqa'],
    ['ru', 'владельца или администратора', '15 минут']
  ])('words self-change and deactivate copy accurately in %s', (locale, selfText, minutes) => {
    const catalogue = messages[locale as keyof typeof messages] as unknown as {
      errors: { staff: { self_change: string } }
      staffAdmin: { confirmDeactivate: string }
    }
    expect(catalogue.errors.staff.self_change).toContain(selfText)
    expect(catalogue.staffAdmin.confirmDeactivate).toContain(minutes)
  })

  it('shows empty and error states', async () => {
    stubApi([])
    const empty = await mountPage()
    expect(empty.find('[data-test="staff-empty"]').exists()).toBe(true)
    empty.unmount()
    vi.stubGlobal('fetch', vi.fn(async () => json({ code: 'auth.forbidden_role', message: 'x' }, 403)))
    const failed = await mountPage()
    expect(failed.get('[data-test="staff-error"]').text()).toContain('You are not allowed to do this.')
  })
})
