// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import OrderChatButton from '../src/ui/chat/OrderChatButton.vue'
import OrderChatPanel from '../src/ui/chat/OrderChatPanel.vue'
import StaffChatInbox from '../src/ui/chat/StaffChatInbox.vue'
import { messages } from '../src/core/i18n'
import { ApiError } from '../src/core/api/errors'
import type { ApiClient } from '../src/core/api/client'
import { staffChatUnreadApi, type ChatUnreadSummary, type OrderChatApi } from '../src/core/api/orderChat'
import type { Me } from '../src/core/api/types'
import { setOrderChatDeps } from '../src/core/stores/orderChat'
import { useSessionStore } from '../src/core/stores/session'
import { setStaffChatUnreadDeps, staffChatUnreadPollMs, useStaffChatUnreadStore } from '../src/core/stores/staffChatUnread'

let timers: { fn: () => void; ms: number; id: number }[]
let nextId: number
const setTimer = (fn: () => void, ms: number) => {
  const id = ++nextId
  timers.push({ fn, ms, id })
  return id
}
const clearTimer = (handle: unknown) => {
  timers = timers.filter((x) => x.id !== handle)
}

function fire() {
  const due = timers
  timers = []
  due.forEach((x) => x.fn())
}

function summary(overrides: Partial<ChatUnreadSummary> = {}): ChatUnreadSummary {
  return {
    total: 3,
    orders: [
      { order_id: 'o1', order_number: 101, customer_name: 'Ali', unread: 2, last_text: 'Non bormi?', last_at: '2026-12-14T05:00:00Z' },
      { order_id: 'o2', order_number: 102, customer_name: null, unread: 1, last_text: null, last_at: '2026-12-14T05:10:00Z' }
    ],
    ...overrides
  }
}

function install(current: { summary: ChatUnreadSummary }) {
  const unread = vi.fn(async () => current.summary)
  const thread = vi.fn(async () => ({ messages: [{ id: 'm1', sender: 'customer' as const, kind: 'text' as const, text: 'Non bormi?', audio_url: null, duration_ms: null, created_at: '2026-12-14T05:00:00Z', read: true, mine: false }], can_send: true, closed_reason: null, store_phone: null }))
  const chatClient = { thread, sendText: vi.fn(), sendVoice: vi.fn(), audio: vi.fn() } as unknown as OrderChatApi
  setStaffChatUnreadDeps({ client: { unread }, setTimer, clearTimer })
  setOrderChatDeps({ clients: { customer: chatClient, staff: chatClient }, setTimer: () => 0, clearTimer: () => undefined })
  return { unread, thread }
}

function signIn(roles: string[]) {
  const session = useSessionStore()
  session.$patch({ status: 'signed_in', me: { id: 'u1', roles } as unknown as Me })
}

const body = () => new DOMWrapper(document.body)
const stubs = { 'q-icon': true, 'q-spinner': true }

function plugins() {
  return [createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]] as never[]
}

beforeEach(() => {
  setActivePinia(createPinia())
  useStaffChatUnreadStore().resetForSession()
  timers = []
  nextId = 0
})

afterEach(() => {
  document.body.innerHTML = ''
})

describe('staff chat unread api', () => {
  it('reads the unread summary', async () => {
    const request = vi.fn(async () => summary())
    await staffChatUnreadApi({ request } as unknown as ApiClient).unread()
    expect(request).toHaveBeenCalledWith('/staff/chat/unread')
  })
})

describe('staff chat unread store', () => {
  it('polls every 15 s while watched and stops when the last watcher leaves', async () => {
    const { unread } = install({ summary: summary() })
    const store = useStaffChatUnreadStore()
    const stopA = store.start()
    const stopB = store.start()
    await flushPromises()
    expect(unread).toHaveBeenCalledTimes(1)
    expect(store.total).toBe(3)
    expect(store.unreadFor('o1')).toBe(2)
    expect(store.unreadFor('nope')).toBe(0)
    expect(timers.map((x) => x.ms)).toEqual([staffChatUnreadPollMs])
    fire()
    await flushPromises()
    expect(unread).toHaveBeenCalledTimes(2)
    stopA()
    stopA()
    expect(timers).toHaveLength(1)
    stopB()
    expect(timers).toHaveLength(0)
    fire()
    await flushPromises()
    expect(unread).toHaveBeenCalledTimes(2)
  })

  it('ignores a response that arrives after the watcher stopped', async () => {
    let release: (value: ChatUnreadSummary) => void = () => undefined
    const { unread } = install({ summary: summary() })
    unread.mockImplementationOnce(() => new Promise<ChatUnreadSummary>((resolve) => (release = resolve)))
    const store = useStaffChatUnreadStore()
    const stop = store.start()
    stop()
    release(summary())
    await flushPromises()
    expect(store.total).toBe(0)
    expect(timers).toHaveLength(0)
  })

  it('treats 403 as nothing unread and keeps the last value on other errors', async () => {
    const { unread } = install({ summary: summary() })
    const store = useStaffChatUnreadStore()
    store.start()
    await flushPromises()
    unread.mockRejectedValueOnce(new Error('offline'))
    fire()
    await flushPromises()
    expect(store.total).toBe(3)
    expect(store.state).toBe('ready')
    unread.mockRejectedValueOnce(new ApiError('auth.forbidden', 403, 'no'))
    fire()
    await flushPromises()
    expect(store.total).toBe(0)
    expect(store.orders).toEqual([])
    expect(store.state).toBe('ready')
    expect(timers).toHaveLength(1)
  })

  it('stops and forgets everything when the session resets', async () => {
    const { unread } = install({ summary: summary() })
    const store = useStaffChatUnreadStore()
    const stop = store.start()
    await flushPromises()
    store.resetForSession()
    expect(store.total).toBe(0)
    expect(store.orders).toEqual([])
    expect(timers).toHaveLength(0)
    stop()
    const stopNext = store.start()
    await flushPromises()
    expect(unread).toHaveBeenCalledTimes(2)
    expect(timers).toHaveLength(1)
    stopNext()
    expect(timers).toHaveLength(0)
  })
})

describe('StaffChatInbox', () => {
  it('shows the total, lists unread orders and opens a chat from a row', async () => {
    const current = { summary: summary() }
    const { unread, thread } = install(current)
    signIn(['operator'])
    const wrapper = mount(StaffChatInbox, { attachTo: document.body, global: { plugins: plugins(), stubs } })
    await flushPromises()
    expect(wrapper.find('[data-test="staff-chat-total"]').text()).toBe('3')
    expect(wrapper.find('[data-test="staff-chat-list"]').exists()).toBe(false)
    await wrapper.find('[data-test="staff-chat-toggle"]').trigger('click')
    await flushPromises()
    const rows = wrapper.findAll('[data-test="staff-chat-row"]')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.text()).toContain('Buyurtma № 101')
    expect(rows[0]!.find('[data-test="staff-chat-row-name"]').text()).toBe('Ali')
    expect(rows[0]!.find('[data-test="staff-chat-row-text"]').text()).toBe('Non bormi?')
    expect(rows[0]!.find('[data-test="staff-chat-row-time"]').text()).toBe('10:00')
    expect(rows[0]!.find('[data-test="staff-chat-row-unread"]').text()).toBe('2')
    expect(rows[1]!.find('[data-test="staff-chat-row-name"]').text()).toBe('Mijoz')
    expect(rows[1]!.find('[data-test="staff-chat-row-text"]').text()).toBe('Ovozli xabar')
    current.summary = summary({ total: 1, orders: [summary().orders[1]!] })
    await rows[0]!.trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="staff-chat-list"]').exists()).toBe(false)
    expect(thread).toHaveBeenCalledWith('o1')
    expect(body().find('[data-test="staff-chat-title"]').text()).toBe('Buyurtma № 101 · Ali')
    const calls = unread.mock.calls.length
    await body().find('[data-test="staff-chat-close"]').trigger('click')
    await flushPromises()
    expect(body().find('[data-test="staff-chat-panel"]').exists()).toBe(false)
    expect(unread.mock.calls.length).toBe(calls + 1)
    expect(wrapper.find('[data-test="staff-chat-total"]').text()).toBe('1')
    wrapper.unmount()
    expect(timers).toHaveLength(0)
  })

  it('shows the empty state and no badge when nothing is unread', async () => {
    install({ summary: { total: 0, orders: [] } })
    signIn(['picker'])
    const wrapper = mount(StaffChatInbox, { attachTo: document.body, global: { plugins: plugins(), stubs } })
    await flushPromises()
    expect(wrapper.find('[data-test="staff-chat-total"]').exists()).toBe(false)
    await wrapper.find('[data-test="staff-chat-toggle"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="staff-chat-list-empty"]').text()).toContain('Oʻqilmagan xabar yoʻq.')
  })

  it('is hidden from a cashier and never asks the server', async () => {
    const { unread } = install({ summary: summary() })
    signIn(['cashier'])
    const wrapper = mount(StaffChatInbox, { attachTo: document.body, global: { plugins: plugins(), stubs } })
    await flushPromises()
    expect(wrapper.find('[data-test="staff-chat-toggle"]').exists()).toBe(false)
    expect(unread).not.toHaveBeenCalled()
  })
})

describe('OrderChatPanel', () => {
  it('renders the staff thread without a mic and a title without a name', async () => {
    const { thread } = install({ summary: summary() })
    const wrapper = mount(OrderChatPanel, { attachTo: document.body, props: { orderId: 'o2', orderNumber: 102, customerName: null }, global: { plugins: plugins(), stubs } })
    await flushPromises()
    expect(thread).toHaveBeenCalledWith('o2')
    expect(body().find('[data-test="staff-chat-title"]').text()).toBe('Buyurtma № 102')
    expect(body().findAll('[data-test="chat-message"]')).toHaveLength(1)
    expect(body().find('[data-test="chat-input"]').exists()).toBe(true)
    expect(body().find('[data-test="chat-mic"]').exists()).toBe(false)
    await body().find('[data-test="staff-chat-close"]').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('OrderChatButton', () => {
  it.each(['owner', 'admin', 'operator', 'picker', 'courier'])('shows the button with the order unread badge to %s and opens the panel', async (role) => {
    install({ summary: summary() })
    signIn([role])
    const wrapper = mount(OrderChatButton, { attachTo: document.body, props: { orderId: 'o1', orderNumber: 101, customerName: 'Ali' }, global: { plugins: plugins(), stubs } })
    await flushPromises()
    expect(wrapper.find('[data-test="staff-chat-open"]').text()).toContain('Mijoz bilan yozishish')
    expect(wrapper.find('[data-test="staff-chat-unread"]').text()).toBe('2')
    await wrapper.find('[data-test="staff-chat-open"]').trigger('click')
    await flushPromises()
    expect(body().find('[data-test="staff-chat-title"]').text()).toBe('Buyurtma № 101 · Ali')
    wrapper.unmount()
    expect(timers).toHaveLength(0)
  })

  it('hides the badge for an order without unread messages and the button from a cashier', async () => {
    install({ summary: summary() })
    signIn(['picker'])
    const quiet = mount(OrderChatButton, { attachTo: document.body, props: { orderId: 'o9', orderNumber: 109 }, global: { plugins: plugins(), stubs } })
    await flushPromises()
    expect(quiet.find('[data-test="staff-chat-open"]').exists()).toBe(true)
    expect(quiet.find('[data-test="staff-chat-unread"]').exists()).toBe(false)
    quiet.unmount()
    signIn(['cashier'])
    const hidden = mount(OrderChatButton, { attachTo: document.body, props: { orderId: 'o1', orderNumber: 101 }, global: { plugins: plugins(), stubs } })
    await flushPromises()
    expect(hidden.find('[data-test="staff-chat-open"]').exists()).toBe(false)
  })
})
