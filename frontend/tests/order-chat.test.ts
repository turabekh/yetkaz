// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import ChatThread from '../src/ui/chat/ChatThread.vue'
import OrderPage from '../src/ui/customer/orders/OrderPage.vue'
import OrdersPage from '../src/ui/customer/orders/OrdersPage.vue'
import { messages } from '../src/core/i18n'
import { ApiError } from '../src/core/api/errors'
import { orderChatApi, staffChatBase, type ChatMessage, type ChatThread as Thread, type OrderChatApi } from '../src/core/api/orderChat'
import type { ApiClient } from '../src/core/api/client'
import type { Order } from '../src/core/api/orders'
import { chatPollMs, setOrderChatDeps, useOrderChatStore } from '../src/core/stores/orderChat'
import type { MediaRecorderLike, RecorderEnv } from '../src/core/voice/recorder'

class FakeRecorder implements MediaRecorderLike {
  static isTypeSupported(mime: string) {
    return mime === 'audio/webm'
  }
  state = 'inactive'
  ondataavailable: ((event: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  constructor(readonly stream: MediaStream, readonly options?: { mimeType?: string }) {}
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    this.ondataavailable?.({ data: new Blob(['abc'], { type: 'audio/webm' }) })
    this.onstop?.()
  }
}

interface Clock {
  t: number
  timers: { fn: () => void; at: number; id: number }[]
  advance(ms: number): void
}

function makeClock(): Clock {
  const clock: Clock = {
    t: 1000,
    timers: [],
    advance(ms) {
      const end = clock.t + ms
      for (;;) {
        const due = clock.timers.filter((x) => x.at <= end).sort((a, b) => a.at - b.at)[0]
        if (!due) break
        clock.t = due.at
        clock.timers = clock.timers.filter((x) => x !== due)
        due.fn()
      }
      clock.t = end
    }
  }
  return clock
}

function message(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return { id: 'm1', sender: 'customer', kind: 'text', text: 'Salom', audio_url: null, duration_ms: null, created_at: '2026-12-14T05:00:00Z', read: false, mine: true, ...overrides }
}

function thread(overrides: Partial<Thread> = {}): Thread {
  return { messages: [], can_send: true, closed_reason: null, store_phone: '+998901112233', ...overrides }
}

function fakeClient(current: { thread: Thread }) {
  let n = 0
  const client = {
    thread: vi.fn(async () => current.thread),
    sendText: vi.fn(async (...args: [orderId: string, text: string, clientId: string]) => message({ id: `s${++n}`, text: args[1] })),
    sendVoice: vi.fn(async (_orderId: string, input: { durationMs: number; clientId: string }) => message({ id: `v${++n}`, kind: 'voice', text: null, audio_url: '/api/orders/o1/messages/v1/audio', duration_ms: input.durationMs })),
    audio: vi.fn(async () => new Blob(['a']))
  }
  return client satisfies OrderChatApi
}

let clock: Clock
let keys: number

function install(client: OrderChatApi) {
  let nextId = 0
  const track = { stop: vi.fn() }
  const setTimer = (fn: () => void, ms: number) => {
    const id = ++nextId
    clock.timers.push({ fn, at: clock.t + ms, id })
    return id
  }
  const clearTimer = (handle: unknown) => {
    clock.timers = clock.timers.filter((x) => x.id !== handle)
  }
  const env: RecorderEnv = {
    isSecureContext: true,
    getUserMedia: vi.fn(async () => ({ getTracks: () => [track] }) as unknown as MediaStream),
    MediaRecorder: FakeRecorder,
    now: () => clock.t,
    setTimer,
    clearTimer
  }
  setOrderChatDeps({ clients: { customer: client, staff: client }, env, newKey: () => `key-${++keys}`, now: () => clock.t, setTimer, clearTimer })
  return { track }
}

beforeEach(() => {
  setActivePinia(createPinia())
  clock = makeClock()
  keys = 0
})

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('order chat api', () => {
  it('uses the base path and strips /api from audio urls', async () => {
    const request = vi.fn(async () => ({}))
    const download = vi.fn(async () => ({ blob: new Blob(['a']), filename: null }))
    const client = { request, download } as unknown as ApiClient
    const staff = orderChatApi(client, staffChatBase)
    await staff.thread('o 1')
    expect(request).toHaveBeenCalledWith('/staff/orders/o%201/messages')
    await orderChatApi(client).sendText('o1', 'Salom', 'k1')
    expect(request).toHaveBeenLastCalledWith('/orders/o1/messages', expect.objectContaining({ method: 'POST', body: JSON.stringify({ text: 'Salom', client_id: 'k1' }) }))
    await orderChatApi(client).audio('/api/orders/o1/messages/m1/audio')
    expect(download).toHaveBeenCalledWith('/orders/o1/messages/m1/audio', 'audio/*')
  })
})

describe('order chat store', () => {
  it('polls every 5 s while open and stops on close', async () => {
    const current = { thread: thread() }
    const client = fakeClient(current)
    install(client)
    const chat = useOrderChatStore()
    await chat.open('o1')
    expect(chat.state).toBe('ready')
    expect(client.thread).toHaveBeenCalledTimes(1)
    current.thread = thread({ messages: [message({ id: 'm2', sender: 'store', mine: false, text: 'Ha' })] })
    clock.advance(chatPollMs)
    await flushPromises()
    expect(client.thread).toHaveBeenCalledTimes(2)
    expect(chat.messages.map((m) => m.id)).toEqual(['m2'])
    clock.advance(chatPollMs)
    await flushPromises()
    expect(client.thread).toHaveBeenCalledTimes(3)
    chat.close()
    clock.advance(chatPollMs * 4)
    await flushPromises()
    expect(client.thread).toHaveBeenCalledTimes(3)
    expect(clock.timers).toHaveLength(0)
    expect(chat.messages).toEqual([])
  })

  it('ignores a thread response that arrives after the chat was closed', async () => {
    let release: (value: Thread) => void = () => undefined
    const client = fakeClient({ thread: thread() })
    client.thread.mockImplementationOnce(() => new Promise<Thread>((resolve) => (release = resolve)))
    install(client)
    const chat = useOrderChatStore()
    const opening = chat.open('o1')
    chat.close()
    release(thread({ messages: [message()] }))
    await opening
    expect(chat.messages).toEqual([])
    expect(chat.state).toBe('idle')
    expect(clock.timers).toHaveLength(0)
  })

  it('shows a sent text at once and replaces it with the server message', async () => {
    const client = fakeClient({ thread: thread() })
    install(client)
    const chat = useOrderChatStore()
    await chat.open('o1')
    expect(chat.sendText('  Non bormi?  ')).toBe(true)
    expect(chat.outbox).toMatchObject([{ clientId: 'key-1', text: 'Non bormi?', status: 'sending' }])
    await flushPromises()
    expect(client.sendText).toHaveBeenCalledWith('o1', 'Non bormi?', 'key-1')
    expect(chat.outbox).toEqual([])
    expect(chat.messages.map((m) => m.text)).toEqual(['Non bormi?'])
  })

  it('keeps a failed message with a retry that reuses the same client_id', async () => {
    const client = fakeClient({ thread: thread() })
    client.sendText.mockRejectedValueOnce(new ApiError('chat.too_many', 429, 'too many'))
    install(client)
    const chat = useOrderChatStore()
    await chat.open('o1')
    chat.sendText('Salom')
    await flushPromises()
    expect(chat.outbox).toMatchObject([{ clientId: 'key-1', status: 'failed', errorCode: 'chat.too_many' }])
    expect(chat.messages).toEqual([])
    chat.retry('key-1')
    await flushPromises()
    expect(client.sendText).toHaveBeenCalledTimes(2)
    expect(client.sendText.mock.calls.map((call) => call[2])).toEqual(['key-1', 'key-1'])
    expect(chat.outbox).toEqual([])
    expect(chat.messages).toHaveLength(1)
  })

  it('sends messages one at a time in order', async () => {
    const client = fakeClient({ thread: thread() })
    const order: string[] = []
    let releaseFirst: () => void = () => undefined
    client.sendText.mockImplementation(async (_orderId: string, text: string) => {
      order.push(`start ${text}`)
      if (text === 'bir') await new Promise<void>((resolve) => (releaseFirst = resolve))
      order.push(`end ${text}`)
      return message({ id: text, text })
    })
    install(client)
    const chat = useOrderChatStore()
    await chat.open('o1')
    chat.sendText('bir')
    chat.sendText('ikki')
    await flushPromises()
    expect(order).toEqual(['start bir'])
    releaseFirst()
    await flushPromises()
    expect(order).toEqual(['start bir', 'end bir', 'start ikki', 'end ikki'])
    expect(chat.messages.map((m) => m.id)).toEqual(['bir', 'ikki'])
  })

  it('closes the composer when the server says the chat is closed', async () => {
    const client = fakeClient({ thread: thread() })
    client.sendText.mockRejectedValueOnce(new ApiError('chat.closed', 409, 'closed'))
    install(client)
    const chat = useOrderChatStore()
    await chat.open('o1')
    chat.sendText('Salom')
    await flushPromises()
    expect(chat.canSend).toBe(false)
    expect(chat.closedReason).toBe('closed')
  })

  it('records a voice message and uploads it with its duration and client_id', async () => {
    const client = fakeClient({ thread: thread() })
    const { track } = install(client)
    const chat = useOrderChatStore()
    await chat.open('o1')
    await chat.startRecording()
    expect(chat.recordPhase).toBe('recording')
    clock.t += 3000
    await chat.stopRecording()
    await flushPromises()
    expect(client.sendVoice).toHaveBeenCalledWith('o1', expect.objectContaining({ durationMs: 3000, clientId: 'key-1', mime: 'audio/webm' }))
    expect(track.stop).toHaveBeenCalled()
    expect(chat.messages).toMatchObject([{ kind: 'voice', duration_ms: 3000 }])
    expect(chat.outbox).toEqual([])
  })

  it('stops a recording at 60 s and sends it', async () => {
    const client = fakeClient({ thread: thread() })
    install(client)
    const chat = useOrderChatStore()
    await chat.open('o1')
    await chat.startRecording()
    clock.advance(60000)
    await flushPromises()
    expect(chat.recordPhase).toBe('idle')
    expect(client.sendVoice).toHaveBeenCalledWith('o1', expect.objectContaining({ durationMs: 60000 }))
  })

  it('reports a too short recording and sends nothing', async () => {
    const client = fakeClient({ thread: thread() })
    install(client)
    const chat = useOrderChatStore()
    await chat.open('o1')
    await chat.startRecording()
    clock.t += 200
    await chat.stopRecording()
    await flushPromises()
    expect(chat.voiceProblem).toBe('too_short')
    expect(client.sendVoice).not.toHaveBeenCalled()
  })

  it('releases the microphone when the chat closes while it is still starting', async () => {
    const client = fakeClient({ thread: thread() })
    const track = { stop: vi.fn() }
    let grant: (stream: MediaStream) => void = () => undefined
    install(client)
    setOrderChatDeps({
      env: { isSecureContext: true, getUserMedia: () => new Promise<MediaStream>((resolve) => (grant = resolve)), MediaRecorder: FakeRecorder, now: () => clock.t, setTimer: () => 0, clearTimer: () => undefined }
    })
    const chat = useOrderChatStore()
    await chat.open('o1')
    const starting = chat.startRecording()
    chat.close()
    grant({ getTracks: () => [track] } as unknown as MediaStream)
    await starting
    expect(track.stop).toHaveBeenCalled()
    expect(chat.recordPhase).toBe('idle')
  })
})

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }

function i18n() {
  return createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages })
}

async function mountThread(props: { mic?: boolean; side?: 'customer' | 'staff' } = {}) {
  const wrapper = mount(ChatThread, { attachTo: document.body, props: { orderId: 'o1', ...props }, global: { plugins: [i18n(), [Quasar, {}]], stubs } })
  await flushPromises()
  return wrapper
}

describe('ChatThread', () => {
  it('renders mine on the right and theirs on the left with time and a read mark', async () => {
    const client = fakeClient({
      thread: thread({
        messages: [
          message({ id: 'm1', text: 'Non bormi?', read: true }),
          message({ id: 'm2', sender: 'store', mine: false, text: 'Bor' }),
          message({ id: 'm3', sender: 'store', mine: false, kind: 'voice', text: null, audio_url: '/api/orders/o1/messages/m3/audio', duration_ms: 65000 })
        ]
      })
    })
    install(client)
    const wrapper = await mountThread()
    const rows = wrapper.findAll('[data-test="chat-message"]')
    expect(rows.map((row) => row.attributes('data-mine'))).toEqual(['true', 'false', 'false'])
    expect(rows[0]!.classes()).toContain('chat__row--mine')
    expect(rows[1]!.classes()).toContain('chat__row--theirs')
    expect(rows[0]!.text()).toContain('Non bormi?')
    expect(rows[0]!.find('[data-test="chat-time"]').text()).toBe('10:00')
    expect(rows[0]!.find('[data-test="chat-read"]').text()).toContain('Oʻqildi')
    expect(rows[1]!.find('[data-test="chat-read"]').exists()).toBe(false)
    expect(rows[1]!.text()).toContain('Doʻkon')
    expect(rows[2]!.find('[data-test="chat-play"]').attributes('aria-label')).toBe('Tinglash')
    expect(rows[2]!.find('[data-test="chat-duration"]').text()).toBe('1:05')
    expect(wrapper.find('[data-test="chat-mic"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="chat-closed"]').exists()).toBe(false)
  })

  it('shows the empty state and hides the mic when asked', async () => {
    install(fakeClient({ thread: thread() }))
    const wrapper = await mountThread({ mic: false, side: 'staff' })
    expect(wrapper.find('[data-test="chat-empty"]').text()).toContain('Savolingiz boʻlsa, yozing yoki ayting')
    expect(wrapper.find('[data-test="chat-input"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="chat-mic"]').exists()).toBe(false)
  })

  it('shows the closed notice with a call link instead of the composer', async () => {
    install(fakeClient({ thread: thread({ can_send: false, closed_reason: 'closed', messages: [message()] }) }))
    const wrapper = await mountThread()
    expect(wrapper.find('[data-test="chat-closed"]').text()).toContain('Bu buyurtma boʻyicha yozishish yopilgan.')
    expect(wrapper.find('[data-test="chat-call"]').attributes('href')).toBe('tel:+998901112233')
    expect(wrapper.find('[data-test="chat-composer"]').exists()).toBe(false)
  })

  it('sends typed text, shows a failed message with its reason and resends it', async () => {
    const client = fakeClient({ thread: thread() })
    client.sendText.mockRejectedValueOnce(new ApiError('chat.too_many', 429, 'too many'))
    install(client)
    const wrapper = await mountThread()
    expect(wrapper.find('[data-test="chat-send"]').attributes('disabled')).toBeDefined()
    await wrapper.find('[data-test="chat-input"]').setValue('Salom')
    await wrapper.find('[data-test="chat-send"]').trigger('click')
    await flushPromises()
    expect((wrapper.find('[data-test="chat-input"]').element as HTMLInputElement).value).toBe('')
    expect(wrapper.find('[data-test="chat-failed"]').text()).toContain('Juda koʻp xabar')
    await wrapper.find('[data-test="chat-resend"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="chat-outgoing"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="chat-message"]')).toHaveLength(1)
  })

  it('shows a load error with a retry that recovers', async () => {
    const client = fakeClient({ thread: thread({ messages: [message()] }) })
    client.thread.mockRejectedValueOnce(new Error('offline'))
    install(client)
    const wrapper = await mountThread()
    expect(wrapper.find('[data-test="chat-error"]').text()).toContain('Xabarlarni yuklab boʻlmadi.')
    await wrapper.find('[data-test="chat-retry"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="chat-message"]')).toHaveLength(1)
  })

  it('stops polling when it unmounts', async () => {
    const client = fakeClient({ thread: thread() })
    install(client)
    const wrapper = await mountThread()
    wrapper.unmount()
    clock.advance(chatPollMs * 3)
    await flushPromises()
    expect(client.thread).toHaveBeenCalledTimes(1)
  })
})

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function order(overrides: Partial<Order> = {}): Order {
  return {
    id: 'o1', number: 101, status: 'picking', placed_at: '2026-12-14T05:30:00Z', timeline: [{ status: 'confirmed', at: '2026-12-14T05:30:00Z', reason: null }], version: '1',
    substitution_policy: 'call_me', payment_method: 'cash', payment_status: 'unpaid',
    address: { lat: '40.78', lng: '72.34', landmark: 'Bazaar', street: null, house: null, phone: '+998901234567', label: null },
    delivery_zone_name: null, subtotal: 10000, delivery_fee: 0, total: 10000, note: null, items: [], unread_messages: 2, ...overrides
  }
}

function stubFetch(current: Order, storePhone: string | null) {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/orders/o1') return json(current)
    if (url === '/api/orders') return json({ items: [current, order({ id: 'o2', number: 102, unread_messages: 0 })], next_cursor: null })
    if (url.startsWith('/api/orders/o1/status')) return json({ status: current.status, version: current.version, changed: false })
    if (url === '/api/checkout/options') return json({ payment_methods: ['cash'], transfer_card: null, min_total: 0, ordering_enabled: true, substitution_policies: ['call_me'], default_address: null, store_phone: storePhone })
    return json({})
  }))
}

async function mountPage(component: typeof OrderPage | typeof OrdersPage, path: string) {
  const empty = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', name: 'customer-home', component: empty }, { path: '/orders', component: empty }, { path: '/orders/:id', name: 'customer-order', component: empty }] })
  await router.push(path)
  const wrapper = mount(component, { attachTo: document.body, global: { plugins: [i18n(), [Quasar, {}], router], stubs: { ...stubs, ReorderAction: true, OrderTracking: true } } })
  await flushPromises()
  return wrapper
}

describe('customer order page chat', () => {
  it('shows the chat button with the unread badge and a call button', async () => {
    install(fakeClient({ thread: thread({ messages: [message({ id: 'm9', sender: 'store', mine: false, text: 'Bor' })] }) }))
    stubFetch(order(), '+998 90 111 22 33')
    const wrapper = await mountPage(OrderPage, '/orders/o1')
    expect(wrapper.find('[data-test="order-chat-open"]').attributes('aria-label')).toBe('Doʻkon bilan yozishish')
    expect(wrapper.find('[data-test="order-chat-unread"]').text()).toBe('2')
    const call = wrapper.find('[data-test="order-call"]')
    expect(call.attributes('aria-label')).toBe('Doʻkonga qoʻngʻiroq qilish')
    expect(call.attributes('href')).toBe('tel:+998901112233')
    expect(wrapper.find('[data-test="order-chat"]').exists()).toBe(false)
    await wrapper.find('[data-test="order-chat-open"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="order-chat"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-test="chat-message"]')).toHaveLength(1)
    await wrapper.find('[data-test="order-chat-close"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="order-chat"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="order-chat-unread"]').exists()).toBe(false)
    expect(useOrderChatStore().isOpen).toBe(false)
  })

  it('hides the badge and the call button when there is nothing unread and no store phone', async () => {
    install(fakeClient({ thread: thread() }))
    stubFetch(order({ unread_messages: 0 }), null)
    const wrapper = await mountPage(OrderPage, '/orders/o1')
    expect(wrapper.find('[data-test="order-chat-open"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="order-chat-unread"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="order-call"]').exists()).toBe(false)
  })

  it('marks orders with unread messages in the list', async () => {
    stubFetch(order(), null)
    const wrapper = await mountPage(OrdersPage, '/orders')
    const rows = wrapper.findAll('[data-test="orders-row"]')
    expect(rows).toHaveLength(2)
    expect(rows[0]!.find('[data-test="orders-unread"]').text()).toContain('2 ta yangi xabar')
    expect(rows[1]!.find('[data-test="orders-unread"]').exists()).toBe(false)
  })
})

describe('pending messages', () => {
  it('hides an outgoing message once the server thread already contains its client id', () => {
    setActivePinia(createPinia())
    const chat = useOrderChatStore()
    chat.outbox = [{ clientId: 'c1', kind: 'text', text: 'Salom', durationMs: null, createdAt: '2026-12-14T10:00:00Z', status: 'sending', errorCode: null }]
    expect(chat.pending).toHaveLength(1)
    chat.messages = [{ id: 'm1', sender: 'customer', kind: 'text', text: 'Salom', audio_url: null, duration_ms: null, created_at: '2026-12-14T10:00:01Z', read: false, mine: true, client_id: 'c1' }]
    expect(chat.pending).toHaveLength(0)
  })
})
