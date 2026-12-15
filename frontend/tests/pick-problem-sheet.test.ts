// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import PickListPage from '../src/ui/staff/picking/PickListPage.vue'
import MicButton from '../src/ui/base/MicButton.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { usePickListStore } from '../src/core/stores/picking'
import { setOrderChatDeps, useOrderChatStore } from '../src/core/stores/orderChat'
import { canPickLess, isShortPick, isShortQty, shortRange } from '../src/core/domain/picking'
import type { Me } from '../src/core/api/types'
import type { PickLine } from '../src/core/api/picking'
import type { ChatMessage, OrderChatApi } from '../src/core/api/orderChat'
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

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

function line(overrides: Partial<PickLine> = {}): PickLine {
  return { id: 'm', product_id: 'p-m', name_uz: 'Sut', name_ru: 'Молоко', unit: 'piece', step: '1', is_weighed: false, requested_qty: '5.000', picked_qty: null, status: 'pending', shelf_location: 'B-1', zone: 'B', barcodes: [], unit_price: 9000, line_total: 45000, weight_approval: null, request: null, ...overrides }
}
function list(lines: PickLine[] = [line()], overrides: Record<string, unknown> = {}) {
  return { id: 'o1', number: 7, status: 'picking', customer_first_name: 'Zara', placed_at: '2026-11-19T09:30:00Z', substitution_policy: 'call_me', note: 'Darvoza kodi 12', customer_phone: '+998 90 123 45 67', landmark: 'Bozor yonida', payment_method: 'cash', picker: { id: 'u1', name: 'ali' }, progress: { done: 0, total: lines.length }, lines, ...overrides }
}

const bodies: { url: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []
function stub(handler: (url: string, init?: RequestInit) => Response | undefined) {
  bodies.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === 'POST') bodies.push({ url, body: JSON.parse(String(init.body ?? '{}')) })
    return handler(url, init) ?? fail('internal', 500)
  }))
}

let clock: number
let keys: number
function message(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return { id: 'm1', sender: 'store', kind: 'text', text: 'Salom', audio_url: null, duration_ms: null, created_at: '2026-12-14T05:00:00Z', read: false, mine: true, ...overrides }
}
function installChat(options: { secure?: boolean; canSend?: boolean; voiceFails?: boolean } = {}) {
  let n = 0
  const client = {
    thread: vi.fn(async () => ({ messages: [], can_send: options.canSend ?? true, closed_reason: options.canSend === false ? ('closed' as const) : null, store_phone: null })),
    sendText: vi.fn(async (...args: [orderId: string, text: string, clientId: string]) => message({ id: `s${++n}`, text: args[1] })),
    sendVoice: vi.fn(async (_orderId: string, input: { durationMs: number; clientId: string }) => {
      if (options.voiceFails) throw new Error('offline')
      return message({ id: `v${++n}`, kind: 'voice', text: null, duration_ms: input.durationMs })
    }),
    audio: vi.fn(async () => new Blob(['a']))
  }
  const env: RecorderEnv = {
    isSecureContext: options.secure ?? true,
    getUserMedia: vi.fn(async () => ({ getTracks: () => [{ stop: vi.fn() }] }) as unknown as MediaStream),
    MediaRecorder: FakeRecorder,
    now: () => clock,
    setTimer: () => 0,
    clearTimer: () => undefined
  }
  setOrderChatDeps({ clients: { customer: client as unknown as OrderChatApi, staff: client as unknown as OrderChatApi }, env, newKey: () => `key-${++keys}`, now: () => clock, setTimer: () => 0, clearTimer: () => undefined })
  return client
}

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
const body = () => new DOMWrapper(document.body)

async function mountPage(roles: string[] = ['picker']) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/staff/picking/:id', component: { template: '<div />' } }, { path: '/:rest(.*)*', component: { template: '<div />' } }] })
  await router.push('/staff/picking/o1')
  const wrapper = mount(PickListPage, { attachTo: document.body, global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs } })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

async function openSheet(payload: ReturnType<typeof list> = list(), handler: (url: string, init?: RequestInit) => Response | undefined = () => undefined) {
  stub((url, init) => handler(url, init) ?? (url === '/api/staff/picking/orders/o1' ? json(payload) : undefined))
  const wrapper = await mountPage()
  await wrapper.get('[data-test="pick-not-found"]').trigger('click')
  return wrapper
}

async function speak(wrapper: Awaited<ReturnType<typeof mountPage>>) {
  const mic = wrapper.findComponent(MicButton)
  mic.vm.$emit('start')
  await flushPromises()
  clock += 3000
  mic.vm.$emit('stop')
  await flushPromises()
}

beforeEach(() => {
  localStorage.clear()
  Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => true })
  clock = 1000
  keys = 0
  installChat()
})
afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('short pick rules', () => {
  it.each([
    ['2', '5.000', '1', true],
    ['5', '5.000', '1', false],
    ['6', '5.000', '1', false],
    ['0', '5.000', '1', false],
    ['1.5', '5.000', '1', false],
    ['1.5', '3', '0.5', true],
    ['x', '3', '1', false]
  ])('qty %s of %s by step %s is a short pick: %s', (qty, requested, step, expected) => {
    expect(isShortQty(qty, requested, step)).toBe(expected)
  })

  it('offers less only for unweighed lines above one step and bounds the stepper', () => {
    expect(canPickLess(line())).toBe(true)
    expect(canPickLess(line({ requested_qty: '1' }))).toBe(false)
    expect(canPickLess(line({ is_weighed: true }))).toBe(false)
    expect(shortRange(line())).toEqual({ step: 1, min: 1, max: 4 })
    expect(shortRange(line({ requested_qty: '2.5', step: '0.5' }))).toEqual({ step: 0.5, min: 0.5, max: 2 })
    expect(isShortPick(line({ status: 'picked', picked_qty: '2.000' }))).toBe(true)
    expect(isShortPick(line({ status: 'picked', picked_qty: '5.000' }))).toBe(false)
  })

  it('refuses a short pick that is not below the request or off the step', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json(list()) : undefined))
    await mountPage()
    const store = usePickListStore()
    expect(store.pickShort('m', '5')).toBe(false)
    expect(store.pickShort('m', '1.5')).toBe(false)
    expect(bodies).toEqual([])
  })
})

describe('picker problem sheet', () => {
  it('opens from the Muammo button with the product, the quantity and the choices in order', async () => {
    const wrapper = await openSheet()
    expect(wrapper.get('[data-test="pick-not-found"]').attributes('aria-label')).toBe('Muammo')
    expect(wrapper.get('[data-test="problem-title"]').text()).toBe('Sut · 5 dona')
    const sheet = wrapper.get('[data-test="sub-sheet"]')
    expect(sheet.findAll('.app-button').slice(0, 3).map((button) => button.text())).toEqual(['Kamroq bor', 'Umuman yoʻq', 'Oʻrniga boshqa mahsulot'])
    expect(wrapper.get('[data-test="problem-contact"]').text()).toContain('Mijoz bilan bogʻlanish')
    expect(wrapper.findAll('.sheet__tile').map((tile) => tile.text())).toEqual(['Qoʻngʻiroq', 'Ovozli xabar', 'Yozish'])
    expect(wrapper.get('[data-test="problem-policy"]').text()).toBe(messages.uz.picking.policy.call_me)
  })

  it('picks less than requested with the chosen quantity and shows both numbers on the row', async () => {
    const wrapper = await openSheet(list(), (url) => (url.endsWith('/items/m/pick') ? json(line({ status: 'picked', picked_qty: '2.000' })) : undefined))
    await wrapper.get('[data-test="problem-less"]').trigger('click')
    expect(wrapper.get('[data-test="problem-less-submit"]').text()).toBe('4 dona olaman')
    expect(wrapper.get('[data-test="problem-less-qty"] [data-test="increase"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="problem-less-qty"] [data-test="decrease"]').trigger('click')
    await wrapper.get('[data-test="problem-less-qty"] [data-test="decrease"]').trigger('click')
    expect(wrapper.get('[data-test="problem-less-submit"]').text()).toBe('2 dona olaman')
    await wrapper.get('[data-test="problem-less-submit"]').trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/staff/picking/orders/o1/items/m/pick', body: { client_action_id: expect.any(String), qty: '2' } }])
    expect(wrapper.find('[data-test="sub-sheet"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pick-qty"]').text()).toBe('5 dona → 2 dona')
    expect(wrapper.get('[data-test="pick-line"]').attributes('data-status')).toBe('picked')
  })

  it('puts the row back and shows the reason when the server refuses the short pick', async () => {
    const wrapper = await openSheet(list(), (url) => (url.endsWith('/items/m/pick') ? fail('picking.weight_invalid', 422) : undefined))
    await wrapper.get('[data-test="problem-less"]').trigger('click')
    await wrapper.get('[data-test="problem-less-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="pick-line"]').attributes('data-status')).toBe('pending')
    expect(wrapper.get('[data-test="pick-qty"]').text()).toBe('5 dona')
    expect(wrapper.find('[data-test="pick-error"]').exists()).toBe(true)
  })

  it('does not offer less for a one-piece line', async () => {
    const wrapper = await openSheet(list([line({ requested_qty: '1.000' })]))
    expect(wrapper.find('[data-test="problem-less"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="problem-weigh-hint"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="sub-out"]').exists()).toBe(true)
  })

  it('tells the picker to weigh what there is instead of offering less on a weighed line', async () => {
    const wrapper = await openSheet(list([line({ is_weighed: true, unit: 'kg', step: '0.100', requested_qty: '2.000' })]))
    expect(wrapper.find('[data-test="problem-less"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="problem-weigh-hint"]').text()).toBe(messages.uz.picking.problem.weighHint)
  })

  it('still marks the line out', async () => {
    const wrapper = await openSheet(list(), (url) => (url.endsWith('/items/m/out') ? json(line({ status: 'out', line_total: 0 })) : undefined))
    await wrapper.get('[data-test="sub-out"]').trigger('click')
    await flushPromises()
    expect(bodies).toEqual([{ url: '/api/staff/picking/orders/o1/items/m/out', body: { client_action_id: expect.any(String) } }])
    expect(wrapper.find('[data-test="sub-sheet"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pick-out"]').text()).toBe('Tugagan')
  })

  it('hides the substitute choice when the customer forbids substitutes', async () => {
    const wrapper = await openSheet(list([line()], { substitution_policy: 'no_substitute' }))
    expect(wrapper.find('[data-test="sub-offer"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="problem-policy"]').text()).toBe(messages.uz.picking.policy.no_substitute)
  })

  it('links the call buttons to the customer phone and hides them without one', async () => {
    const wrapper = await openSheet()
    expect(wrapper.get('[data-test="problem-call"]').attributes('href')).toBe('tel:+998901234567')
    expect(wrapper.get('[data-test="pick-call"]').attributes('href')).toBe('tel:+998901234567')
    for (const item of mounted.splice(0)) item.unmount()
    const bare = await openSheet(list([line()], { customer_phone: null }))
    expect(bare.find('[data-test="problem-call"]').exists()).toBe(false)
    expect(bare.find('[data-test="pick-call"]').exists()).toBe(false)
    expect(bare.find('[data-test="problem-voice"]').exists()).toBe(true)
  })

  it('sends one text naming the product and then the voice message, and keeps the sheet open', async () => {
    const client = installChat()
    const wrapper = await openSheet()
    await wrapper.get('[data-test="problem-voice"]').trigger('click')
    await flushPromises()
    expect(client.thread).toHaveBeenCalledWith('o1')
    await speak(wrapper)
    expect(client.sendText).toHaveBeenCalledTimes(1)
    expect(client.sendText).toHaveBeenCalledWith('o1', '«Sut» boʻyicha savol:', expect.any(String))
    expect(client.sendVoice).toHaveBeenCalledTimes(1)
    expect(client.sendVoice).toHaveBeenCalledWith('o1', expect.objectContaining({ durationMs: 3000 }))
    expect(client.sendText.mock.invocationCallOrder[0]).toBeLessThan(client.sendVoice.mock.invocationCallOrder[0] ?? 0)
    expect(wrapper.get('[data-test="problem-voice-sent"]').text()).toBe('Yuborildi. Javob chatda koʻrinadi.')
    expect(wrapper.find('[data-test="sub-sheet"]').exists()).toBe(true)
    await speak(wrapper)
    expect(client.sendVoice).toHaveBeenCalledTimes(2)
    expect(client.sendText).toHaveBeenCalledTimes(1)
  })

  it('shows the recorder problem and sends nothing when recording is not possible', async () => {
    const client = installChat({ secure: false })
    const wrapper = await openSheet()
    await wrapper.get('[data-test="problem-voice"]').trigger('click')
    await flushPromises()
    await speak(wrapper)
    expect(wrapper.get('[data-test="problem-mic"]').text()).toContain(messages.uz.chat.voiceProblem.insecure)
    expect(client.sendText).not.toHaveBeenCalled()
    expect(client.sendVoice).not.toHaveBeenCalled()
    expect(wrapper.find('[data-test="problem-voice-sent"]').exists()).toBe(false)
  })

  it('shows a failed voice message with a resend button instead of the confirmation', async () => {
    installChat({ voiceFails: true })
    const wrapper = await openSheet()
    await wrapper.get('[data-test="problem-voice"]').trigger('click')
    await flushPromises()
    await speak(wrapper)
    expect(wrapper.get('[data-test="problem-voice-failed"]').text()).toContain('Yuborilmadi')
    expect(wrapper.find('[data-test="problem-voice-resend"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="problem-voice-sent"]').exists()).toBe(false)
  })

  it('says the chat is closed instead of showing the mic', async () => {
    installChat({ canSend: false })
    const wrapper = await openSheet()
    await wrapper.get('[data-test="problem-voice"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="problem-mic"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="problem-chat-closed"]').text()).toContain('Bu buyurtma boʻyicha yozishish yopilgan.')
  })

  it('opens the chat with a draft naming the product', async () => {
    const wrapper = await openSheet()
    await wrapper.get('[data-test="problem-write"]').trigger('click')
    await flushPromises()
    const input = body().find('[data-test="chat-input"]').element as HTMLInputElement
    expect(input.value).toBe('«Sut» yoʻq ekan. Oʻrniga nima olaylik?')
    expect(wrapper.find('[data-test="sub-sheet"]').exists()).toBe(true)
  })

  it('closes the chat it opened when the sheet goes away', async () => {
    const wrapper = await openSheet()
    await wrapper.get('[data-test="problem-voice"]').trigger('click')
    await flushPromises()
    expect(useOrderChatStore().orderId).toBe('o1')
    await wrapper.get('[data-test="sub-cancel"]').trigger('click')
    expect(useOrderChatStore().orderId).toBeNull()
  })

  it('hides the chat contact buttons from a role without chat access', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json(list([line()], { picker: null })) : undefined))
    const wrapper = await mountPage(['cashier'])
    await wrapper.get('[data-test="pick-not-found"]').trigger('click')
    expect(wrapper.find('[data-test="sub-out"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="problem-voice"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="problem-write"]').exists()).toBe(false)
  })
})

describe('pick list header', () => {
  it('shows the landmark, payment method, note and a call button beside the chat button', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json(list()) : undefined))
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="pick-customer"]').text()).toContain('Zara')
    expect(wrapper.get('[data-test="pick-landmark"]').text()).toBe('Bozor yonida')
    expect(wrapper.get('[data-test="pick-payment"]').text()).toBe('Naqd')
    expect(wrapper.get('[data-test="pick-note"]').text()).toBe('Izoh: Darvoza kodi 12')
    const call = wrapper.get('[data-test="pick-call"]')
    expect(call.attributes('aria-label')).toBe('Qoʻngʻiroq')
    expect(call.attributes('href')).toBe('tel:+998901234567')
    expect(wrapper.find('.pick__head-row [data-test="staff-chat-open"]').exists()).toBe(true)
  })

  it('leaves out the landmark, note and call button when the server sends none', async () => {
    stub((url) => (url === '/api/staff/picking/orders/o1' ? json(list([line()], { landmark: null, note: null, customer_phone: null })) : undefined))
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="pick-landmark"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-note"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="pick-call"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pick-payment"]').text()).toBe('Naqd')
  })
})

describe('pick list opened before anyone took the order', () => {
  it('offers one start button that claims the order and then enables the checklist', async () => {
    installChat()
    const waiting = list([line()], { status: 'confirmed', picker: null })
    const claimed = list([line()], { status: 'picking', picker: { id: 'u1', name: 'Ali' } })
    stub((url, init) => {
      if (url === '/api/staff/picking/orders/o1/claim' && init?.method === 'POST') return json(claimed)
      if (url === '/api/staff/picking/orders/o1') return json(waiting)
      return undefined
    })
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="pick-start-hint"]').text()).toContain('hali hech kim olmagan')
    expect(wrapper.find('[data-test="pick-done"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pick-check"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="pick-start"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="pick-start"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="pick-check"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('[data-test="pick-done"]').exists()).toBe(true)
  })
})
