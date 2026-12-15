// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Notify, Quasar, Screen } from 'quasar'
import type { Component } from 'vue'
import StaffLayout from '../src/ui/staff/StaffLayout.vue'
import AdminLayout from '../src/ui/admin/AdminLayout.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { setStaffOrdersApi, useNewOrdersStore } from '../src/core/stores/newOrders'
import { staffOrdersApi, type NewStaffOrder, type NewStaffOrders } from '../src/core/api/staffOrders'
import { alertsPreferenceKey, newOrdersPollMs } from '../src/core/domain/newOrderAlerts'
import { networkError } from '../src/core/api/errors'
import type { Me } from '../src/core/api/types'
import type { ApiClient } from '../src/core/api/client'

const passthrough = { template: '<div><slot /></div>' }
const order = (id: string, number: number): NewStaffOrder => ({ id, number, created_at: '2026-12-13T05:00:00Z' })

let response: NewStaffOrders | Error = { count: 0, orders: [] }
const newOrders = vi.fn(async (): Promise<NewStaffOrders> => {
  if (response instanceof Error) throw response
  return response
})

const oscillators = vi.fn()
class FakeAudioContext {
  static startState = 'running'
  static instances: FakeAudioContext[] = []
  static resumes = 0
  state = FakeAudioContext.startState
  currentTime = 0
  destination = {}
  constructor() { FakeAudioContext.instances.push(this) }
  resume() {
    FakeAudioContext.resumes += 1
    this.state = 'running'
    return Promise.resolve()
  }
  createOscillator() {
    oscillators()
    return { type: 'sine', frequency: { value: 0 }, connect: () => undefined, start: () => undefined, stop: () => undefined }
  }
  createGain() {
    return { gain: { setValueAtTime: () => undefined, exponentialRampToValueAtTime: () => undefined }, connect: () => undefined }
  }
}

class FakeNotification {
  static permission = 'default'
  static requestPermission = vi.fn(async () => { FakeNotification.permission = 'granted'; return 'granted' })
  static shown: string[] = []
  onclick: (() => void) | null = null
  constructor(_title: string, options: { body: string }) { FakeNotification.shown.push(options.body) }
  close() { return undefined }
}

const mounted: { unmount: () => void }[] = []

async function mountLayout(layout: Component, roles: string[], path: string, pinia = createPinia()) {
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles, locale: 'en', impersonator: null } as unknown as Me
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: passthrough }] })
  await router.push(path)
  await router.isReady()
  const i18n = createI18n({ legacy: false, locale: 'en', fallbackLocale: 'uz', messages })
  const wrapper = mount(layout, {
    global: {
      plugins: [pinia, router, i18n, [Quasar, { plugins: { Notify } }]],
      stubs: { 'q-layout': passthrough, 'q-header': passthrough, 'q-toolbar': passthrough, 'q-toolbar-title': passthrough, 'q-page-container': passthrough, 'q-icon': true, 'q-spinner': true, 'router-view': true }
    }
  })
  toast = vi.spyOn(Notify, 'create').mockImplementation(() => () => undefined)
  mounted.push(wrapper)
  await flushPromises()
  return { wrapper, router, session, pinia, t: i18n.global.t }
}

async function poll() {
  vi.advanceTimersByTime(newOrdersPollMs)
  await flushPromises()
}

let toast: ReturnType<typeof vi.spyOn>

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ count: 0, available: false }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
  vi.stubGlobal('AudioContext', FakeAudioContext)
  vi.stubGlobal('Notification', FakeNotification)
  setStaffOrdersApi({ newOrders })
  newOrders.mockClear()
  oscillators.mockClear()
  FakeAudioContext.startState = 'running'
  FakeAudioContext.resumes = 0
  FakeNotification.permission = 'default'
  FakeNotification.shown = []
  response = { count: 0, orders: [] }
})

afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  setStaffOrdersApi(staffOrdersApi())
  localStorage.clear()
})

describe('new-order badge in the layouts', () => {
  const cases: [string, Component, string[], string, string][] = [
    ['staff', StaffLayout, ['picker'], '/staff', '/staff/picking'],
    ['staff', StaffLayout, ['operator', 'picker'], '/staff', '/staff/operations'],
    ['staff', StaffLayout, ['owner'], '/staff', '/admin/orders'],
    ['admin', AdminLayout, ['admin'], '/admin', '/admin/orders'],
    ['admin', AdminLayout, ['owner', 'operator'], '/admin', '/admin/orders']
  ]

  for (const [name, layout, roles, path, target] of cases) {
    it(`shows the count in the ${name} layout and links ${roles.join('+')} to ${target}`, async () => {
      response = { count: 3, orders: [order('a', 1), order('b', 2), order('c', 3)] }
      const { wrapper, t } = await mountLayout(layout, roles, path)
      const badge = wrapper.find('[data-test="order-alerts-badge"]')
      expect(badge.exists()).toBe(true)
      expect(wrapper.find('[data-test="order-alerts-count"]').text()).toBe('3')
      expect(badge.attributes('href')).toBe(target)
      expect(badge.attributes('aria-label')).toBe(t('staffAlerts.badge', { n: 3 }))
    })
  }

  it('hides the badge when there are no new orders', async () => {
    const { wrapper } = await mountLayout(StaffLayout, ['picker'], '/staff')
    expect(wrapper.find('[data-test="order-alerts"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="order-alerts-badge"]').exists()).toBe(false)
  })

  it('does not poll or render for courier or cashier', async () => {
    const { wrapper } = await mountLayout(StaffLayout, ['courier', 'cashier'], '/staff')
    await poll()
    expect(newOrders).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="order-alerts"]').exists()).toBe(false)
  })
})

describe('new-order toasts from the layout watcher', () => {
  it('toasts a new order after seeding, never for the first load and never twice', async () => {
    response = { count: 1, orders: [order('a', 1)] }
    const { wrapper, t } = await mountLayout(StaffLayout, ['picker'], '/staff')
    Screen.width = 360
    await flushPromises()
    expect(toast).not.toHaveBeenCalled()
    response = { count: 2, orders: [order('b', 2), order('a', 1)] }
    await poll()
    expect(toast).toHaveBeenCalledTimes(1)
    expect(toast.mock.calls[0]?.[0]).toMatchObject({ message: t('staffAlerts.newOrder', { number: 2 }) })
    expect(wrapper.find('[data-test="order-alerts-count"]').text()).toBe('2')
    await poll()
    expect(toast).toHaveBeenCalledTimes(1)
    expect(oscillators).not.toHaveBeenCalled()
  })

  it('combines several new orders into one toast', async () => {
    await mountLayout(AdminLayout, ['owner'], '/admin')
    response = { count: 2, orders: [order('c', 5), order('d', 4)] }
    await poll()
    expect(toast).toHaveBeenCalledTimes(1)
    expect(toast.mock.calls[0]?.[0]).toMatchObject({ message: '2 new orders (№5 and more)' })
  })

  it('keeps polling while the tab is hidden', async () => {
    await mountLayout(StaffLayout, ['picker'], '/staff')
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    document.dispatchEvent(new Event('visibilitychange'))
    newOrders.mockClear()
    await poll()
    expect(newOrders).toHaveBeenCalledTimes(1)
  })

  it('does not re-seed or re-toast when moving between pages of the layout', async () => {
    response = { count: 1, orders: [order('a', 1)] }
    const { router } = await mountLayout(StaffLayout, ['operator'], '/staff/operations')
    response = { count: 2, orders: [order('b', 2), order('a', 1)] }
    await poll()
    expect(toast).toHaveBeenCalledTimes(1)
    await router.push('/staff/picking')
    await flushPromises()
    await poll()
    expect(toast).toHaveBeenCalledTimes(1)
    expect(newOrders).toHaveBeenCalledTimes(3)
  })

  it('tolerates errors silently and keeps the last count', async () => {
    response = { count: 2, orders: [order('a', 1), order('b', 2)] }
    const { wrapper } = await mountLayout(StaffLayout, ['picker'], '/staff')
    response = networkError()
    await poll()
    expect(wrapper.find('[data-test="order-alerts-count"]').text()).toBe('2')
    expect(toast).not.toHaveBeenCalled()
    response = { count: 3, orders: [order('c', 3), order('a', 1), order('b', 2)] }
    await poll()
    expect(toast).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-test="order-alerts-count"]').text()).toBe('3')
  })

  it('stops polling on unmount', async () => {
    const { wrapper } = await mountLayout(StaffLayout, ['picker'], '/staff')
    wrapper.unmount()
    mounted.splice(0)
    newOrders.mockClear()
    await poll()
    await poll()
    expect(newOrders).not.toHaveBeenCalled()
  })

  it('stops polling on sign-out and forgets the previous user', async () => {
    response = { count: 4, orders: [order('a', 1)] }
    const { wrapper, session } = await mountLayout(StaffLayout, ['picker'], '/staff')
    session.sessionLost()
    await flushPromises()
    newOrders.mockClear()
    await poll()
    expect(newOrders).not.toHaveBeenCalled()
    expect(useNewOrdersStore().count).toBe(0)
    expect(wrapper.find('[data-test="order-alerts"]').exists()).toBe(false)
  })

  it('ignores a response that arrives after a newer request was started', async () => {
    setActivePinia(createPinia())
    const store = useNewOrdersStore()
    let releaseFirst: (value: NewStaffOrders) => void = () => undefined
    setStaffOrdersApi({ newOrders: vi.fn().mockReturnValueOnce(new Promise<NewStaffOrders>((resolve) => { releaseFirst = resolve })).mockResolvedValueOnce({ count: 1, orders: [order('a', 1)] }) })
    const first = store.refresh()
    await store.refresh()
    releaseFirst({ count: 9, orders: [order('z', 9)] })
    expect(await first).toEqual([])
    expect(store.count).toBe(1)
  })
})

describe('the header bell', () => {
  it('turns sound and notifications on with one click, remembers it and turns them off', async () => {
    const { wrapper, t } = await mountLayout(StaffLayout, ['picker'], '/staff')
    const bell = wrapper.find('[data-test="order-alerts-bell"]')
    expect(bell.attributes('aria-label')).toBe(t('staffAlerts.enable'))
    expect(bell.attributes('aria-pressed')).toBe('false')
    await bell.trigger('click')
    expect(FakeNotification.requestPermission).toHaveBeenCalled()
    await flushPromises()
    expect(localStorage.getItem(alertsPreferenceKey)).toBe('on')
    expect(bell.attributes('aria-pressed')).toBe('true')
    expect(bell.attributes('aria-label')).toBe(t('staffAlerts.turnOff'))
    await bell.trigger('click')
    expect(localStorage.getItem(alertsPreferenceKey)).toBe('off')
    expect(bell.attributes('aria-pressed')).toBe('false')
  })

  it('beeps and shows a browser notification while hidden when the bell is on', async () => {
    localStorage.setItem(alertsPreferenceKey, 'on')
    FakeNotification.permission = 'granted'
    const { wrapper } = await mountLayout(AdminLayout, ['admin'], '/admin')
    expect(wrapper.find('[data-test="order-alerts-bell"]').attributes('aria-pressed')).toBe('true')
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    response = { count: 1, orders: [order('n', 7)] }
    await poll()
    expect(oscillators).toHaveBeenCalledTimes(2)
    expect(FakeNotification.shown).toEqual(['New order №7'])
    expect(toast).toHaveBeenCalledTimes(1)
  })
})

describe('audio after a reload with the bell on', () => {
  it('resumes a suspended context on the first gesture and before a beep', async () => {
    localStorage.setItem(alertsPreferenceKey, 'on')
    FakeAudioContext.startState = 'suspended'
    for (const instance of FakeAudioContext.instances) instance.state = 'suspended'
    await mountLayout(StaffLayout, ['picker'], '/staff')
    document.dispatchEvent(new Event('pointerdown'))
    await flushPromises()
    expect(FakeAudioContext.resumes).toBe(1)
    document.dispatchEvent(new Event('keydown'))
    await flushPromises()
    expect(FakeAudioContext.resumes).toBe(1)
    for (const instance of FakeAudioContext.instances) instance.state = 'suspended'
    response = { count: 1, orders: [order('s', 11)] }
    await poll()
    expect(FakeAudioContext.resumes).toBe(2)
    expect(oscillators).toHaveBeenCalledTimes(2)
  })

  it('removes the gesture listener on unmount', async () => {
    localStorage.setItem(alertsPreferenceKey, 'on')
    for (const instance of FakeAudioContext.instances) instance.state = 'suspended'
    const { wrapper } = await mountLayout(StaffLayout, ['picker'], '/staff')
    wrapper.unmount()
    mounted.splice(0)
    document.dispatchEvent(new Event('pointerdown'))
    await flushPromises()
    expect(FakeAudioContext.resumes).toBe(0)
  })
})

describe('layout lifecycle', () => {
  it('does not lose a toast when the layout unmounts mid-request', async () => {
    const { wrapper, pinia } = await mountLayout(StaffLayout, ['picker'], '/staff')
    let release: (value: NewStaffOrders) => void = () => undefined
    newOrders.mockImplementationOnce(() => new Promise<NewStaffOrders>((resolve) => { release = resolve }))
    vi.advanceTimersByTime(newOrdersPollMs)
    wrapper.unmount()
    mounted.splice(0)
    release({ count: 1, orders: [order('m', 21)] })
    await flushPromises()
    expect(useNewOrdersStore().seenIds).toEqual([])
    response = { count: 1, orders: [order('m', 21)] }
    const second = await mountLayout(StaffLayout, ['picker'], '/staff', pinia)
    expect(toast).toHaveBeenCalledTimes(1)
    expect(toast.mock.calls[0]?.[0]).toMatchObject({ message: second.t('staffAlerts.newOrder', { number: 21 }) })
  })

  it('switching from the admin to the staff layout gives no new toast', async () => {
    response = { count: 1, orders: [order('a', 1)] }
    const { wrapper, pinia } = await mountLayout(AdminLayout, ['owner'], '/admin/orders')
    wrapper.unmount()
    mounted.splice(0)
    await mountLayout(StaffLayout, ['owner'], '/staff/operations', pinia)
    expect(newOrders).toHaveBeenCalledTimes(2)
    await poll()
    expect(toast).not.toHaveBeenCalled()
  })

  it('impersonation owner to picker keeps one interval and re-seeds without a toast; owner to courier stops polling', async () => {
    response = { count: 1, orders: [order('a', 1)] }
    const { wrapper, session } = await mountLayout(StaffLayout, ['owner'], '/staff')
    const asUser = (roles: string[]) => ({ id: roles[0], username: roles[0], roles, locale: 'en', impersonator: { id: 'u1', username: 'ali' } }) as unknown as Me
    const owner = session.me
    const client = (me: Me | null) => ({ startImpersonation: async () => ({}), stopImpersonation: async () => undefined, me: async () => me ?? owner }) as unknown as ApiClient
    response = { count: 2, orders: [order('b', 2), order('a', 1)] }
    await session.startImpersonation('p1', client(asUser(['picker'])))
    await flushPromises()
    expect(wrapper.find('[data-test="order-alerts-badge"]').attributes('href')).toBe('/staff/picking')
    expect(toast).not.toHaveBeenCalled()
    newOrders.mockClear()
    await poll()
    expect(newOrders).toHaveBeenCalledTimes(1)
    expect(toast).not.toHaveBeenCalled()

    await session.stopImpersonation(client(null))
    await flushPromises()
    await session.startImpersonation('c1', client(asUser(['courier'])))
    await flushPromises()
    newOrders.mockClear()
    await poll()
    await poll()
    expect(newOrders).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="order-alerts"]').exists()).toBe(false)
  })
})

describe('narrow phone header', () => {
  it('keeps the badge and moves sign-out from the header into the drawer menu on a phone', async () => {
    const width = Screen.width
    Screen.width = 360
    response = { count: 128, orders: [order('a', 1)] }
    const { wrapper, t } = await mountLayout(StaffLayout, ['picker'], '/staff')
    expect(wrapper.find('[data-test="order-alerts-count"]').text()).toBe('128')
    const all = wrapper.findAll('[data-test="sign-out"]')
    expect(all).toHaveLength(1)
    const signOut = wrapper.find('[data-test="staff-nav"] [data-test="sign-out"]')
    expect(signOut.exists()).toBe(true)
    expect(signOut.text()).toContain(t('auth.signOut'))
    Screen.width = width
  })

  it('keeps sign-out in the staff header on a wide screen where there is no drawer', async () => {
    const width = Screen.width
    Screen.width = 1024
    const { wrapper } = await mountLayout(StaffLayout, ['picker'], '/staff')
    expect(wrapper.findAll('[data-test="sign-out"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="staff-nav"] [data-test="sign-out"]').exists()).toBe(false)
    Screen.width = width
  })

  it('shows the sign-out label on wider screens', async () => {
    Screen.width = 1024
    const { wrapper, t } = await mountLayout(AdminLayout, ['owner'], '/admin')
    expect(wrapper.find('[data-test="sign-out"]').text()).toContain(t('auth.signOut'))
  })
})
