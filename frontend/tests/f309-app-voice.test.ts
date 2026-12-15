// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import HomeVoice from '../src/ui/customer/voice/HomeVoice.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import { chooseMime, createRecorder, RecorderError, type MediaRecorderLike, type RecorderEnv } from '../src/core/voice/recorder'
import { pollOperatorMs, pollProcessingMs, setVoiceOrderDeps, useVoiceOrderStore } from '../src/core/stores/voiceOrder'
import { ApiError } from '../src/core/api/errors'
import type { AppProposal, AppVoiceApi, AppVoiceRequest } from '../src/core/api/appVoice'
import { useSessionStore } from '../src/core/stores/session'
import { useCartStore } from '../src/core/stores/cart'
import type { Me } from '../src/core/api/types'
import { useFlagsStore } from '../src/core/stores/flags'

class FakeRecorder implements MediaRecorderLike {
  static supported = ['audio/webm;codecs=opus']
  static instances: FakeRecorder[] = []
  static isTypeSupported(mime: string) {
    return FakeRecorder.supported.includes(mime)
  }
  state = 'inactive'
  ondataavailable: ((event: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  constructor(readonly stream: MediaStream, readonly options?: { mimeType?: string }) {
    FakeRecorder.instances.push(this)
  }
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

function fakeStream() {
  const track = { stop: vi.fn() }
  return { track, stream: { getTracks: () => [track] } as unknown as MediaStream }
}

function makeEnv(clock: Clock, overrides: Partial<RecorderEnv> = {}) {
  const media = fakeStream()
  let nextId = 0
  const env: RecorderEnv = {
    isSecureContext: true,
    getUserMedia: vi.fn(async () => media.stream),
    MediaRecorder: FakeRecorder,
    now: () => clock.t,
    setTimer: (fn, ms) => {
      const id = ++nextId
      clock.timers.push({ fn, at: clock.t + ms, id })
      return id
    },
    clearTimer: (handle) => {
      clock.timers = clock.timers.filter((x) => x.id !== handle)
    },
    ...overrides
  }
  return { env, track: media.track }
}

function domError(name: string) {
  return Object.assign(new Error(name), { name })
}

function proposal(overrides: Partial<AppProposal> = {}): AppProposal {
  return {
    id: 'pr1',
    status: 'open',
    lines: [
      { line_id: 'l1', phrase: 'ikki kilo kartoshka', status: 'sure', product_id: 'p1', name: 'Kartoshka', qty: '2.000', qty_text: '2 kg', unit: 'kg', line_total: 24000, choices: [] },
      {
        line_id: 'l2', phrase: 'sut', status: 'choice', product_id: null, name: null, qty: '1.000', qty_text: '1 dona', unit: 'piece', line_total: null,
        choices: [{ product_id: 'm1', name: 'Sut 1 l', price: 11000 }, { product_id: 'm2', name: 'Sut 0,5 l', price: 6000 }]
      }
    ],
    subtotal: 24000,
    delivery_fee: 10000,
    total: 34000,
    address_needed: false,
    can_add: true,
    unresolved: 1,
    unknown: 0,
    ...overrides
  }
}

function request(status: AppVoiceRequest['status'], prop: AppProposal | null = null): AppVoiceRequest {
  return { id: 'r1', status, reason: status === 'needs_operator' ? 'low_confidence' : null, transcript: 'ikki kilo kartoshka, sut', created_at: '2026-11-23T10:00:00Z', proposal: prop }
}

function fakeClient() {
  return {
    upload: vi.fn(async () => ({ id: 'r1', status: 'received' as const })),
    current: vi.fn(async (): Promise<AppVoiceRequest | null> => null),
    show: vi.fn(async () => request('received')),
    choose: vi.fn(async () => proposal()),
    toCart: vi.fn(async () => ({ added: 2, skipped: 0 })),
    remove: vi.fn(async () => proposal()),
    confirm: vi.fn(async () => ({ order_id: 'o1', order_number: 77, total: 34000 })),
    cancel: vi.fn(async () => undefined),
    askOperator: vi.fn(async () => undefined),
    speech: vi.fn(async (): Promise<Blob> => { throw new ApiError('voice.tts_unavailable', 503) })
  }
}

let clock: Clock
let client: ReturnType<typeof fakeClient>
let track: { stop: ReturnType<typeof vi.fn> }
let keyN = 0

function install(overrides: Partial<RecorderEnv> = {}) {
  const made = makeEnv(clock, overrides)
  track = made.track
  setVoiceOrderDeps({ env: made.env, client: client as unknown as AppVoiceApi, newKey: () => `key-${++keyN}`, setTimer: made.env.setTimer, clearTimer: made.env.clearTimer })
  return made.env
}

beforeEach(() => {
  setActivePinia(createPinia())
  useFlagsStore().apply('voice.orders', true)
  FakeRecorder.supported = ['audio/webm;codecs=opus']
  FakeRecorder.instances = []
  clock = makeClock()
  client = fakeClient()
  keyN = 0
  install()
  vi.spyOn(performance, 'now').mockImplementation(() => clock.t)
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('recorder', () => {
  it('chooses webm/opus, then mp4, then ogg', () => {
    expect(chooseMime((m) => m === 'audio/webm;codecs=opus' || m === 'audio/mp4')).toBe('audio/webm;codecs=opus')
    expect(chooseMime((m) => m === 'audio/mp4' || m === 'audio/ogg')).toBe('audio/mp4')
    expect(chooseMime((m) => m === 'audio/ogg')).toBe('audio/ogg')
    expect(chooseMime(() => false)).toBeNull()
  })

  it('records with the chosen mime and returns duration and blob', async () => {
    FakeRecorder.supported = ['audio/mp4']
    const { env } = makeEnv(clock)
    const rec = createRecorder(env)
    await rec.start()
    expect(FakeRecorder.instances[0]?.options?.mimeType).toBe('audio/mp4')
    clock.advance(1500)
    const out = await rec.stop()
    expect(out.mime).toBe('audio/mp4')
    expect(out.durationMs).toBe(1500)
    expect(out.blob.size).toBeGreaterThan(0)
  })

  it('stops by itself at the maximum duration', async () => {
    const { env, track: tr } = makeEnv(clock)
    const results: Promise<unknown>[] = []
    const rec = createRecorder(env, { maxSeconds: 3, onLimit: (r) => results.push(r) })
    await rec.start()
    clock.advance(5000)
    expect(results).toHaveLength(1)
    await expect(results[0]).resolves.toMatchObject({ durationMs: 3000 })
    expect(tr.stop).toHaveBeenCalled()
  })

  it('refuses a recording shorter than half a second', async () => {
    const { env } = makeEnv(clock)
    const rec = createRecorder(env)
    await rec.start()
    clock.advance(300)
    await expect(rec.stop()).rejects.toMatchObject({ code: 'too_short' })
  })

  it('cancel while getUserMedia is pending releases the microphone', async () => {
    const media = fakeStream()
    let resolve: (s: MediaStream) => void = () => undefined
    const { env } = makeEnv(clock, { getUserMedia: () => new Promise<MediaStream>((r) => (resolve = r)) })
    const rec = createRecorder(env)
    const started = rec.start()
    rec.cancel()
    resolve(media.stream)
    await started
    expect(media.track.stop).toHaveBeenCalled()
    expect(FakeRecorder.instances).toHaveLength(0)
  })

  it.each([
    ['NotAllowedError', 'not_allowed'],
    ['NotFoundError', 'no_microphone'],
    ['AbortError', 'failed']
  ])('maps %s to %s', async (name, code) => {
    const { env } = makeEnv(clock, { getUserMedia: () => Promise.reject(domError(name)) })
    await expect(createRecorder(env).start()).rejects.toEqual(new RecorderError(code as never))
  })

  it('reports insecure context and missing MediaRecorder before asking for the microphone', async () => {
    const insecure = makeEnv(clock, { isSecureContext: false })
    await expect(createRecorder(insecure.env).start()).rejects.toMatchObject({ code: 'insecure' })
    const none = makeEnv(clock, { MediaRecorder: undefined })
    await expect(createRecorder(none.env).start()).rejects.toMatchObject({ code: 'unsupported' })
    expect(none.env.getUserMedia).not.toHaveBeenCalled()
  })
})

describe('voice order store', () => {
  async function recordAndSend(ms = 2000) {
    const voice = useVoiceOrderStore()
    await voice.startRecording()
    clock.advance(ms)
    await voice.stopRecording()
    await flushPromises()
    return voice
  }

  it('uploads with an idempotency key, polls every 2 s and shows the proposal', async () => {
    client.show.mockResolvedValueOnce(request('received')).mockResolvedValueOnce(request('transcribed')).mockResolvedValue(request('proposed', proposal()))
    const voice = await recordAndSend()
    expect(client.upload).toHaveBeenCalledWith(expect.objectContaining({ mime: 'audio/webm', durationMs: 2000, idempotencyKey: 'key-1' }))
    expect(track.stop).toHaveBeenCalled()
    clock.advance(0)
    await flushPromises()
    expect(voice.phase).toBe('processing')
    expect(client.show).toHaveBeenCalledTimes(1)
    clock.advance(pollProcessingMs - 1)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
    clock.advance(1)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(2)
    clock.advance(pollProcessingMs)
    await flushPromises()
    expect(voice.phase).toBe('proposal')
    expect(voice.proposal?.id).toBe('pr1')
    clock.advance(20000)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(3)
  })

  it('keeps polling at 5 s while an operator checks the order', async () => {
    client.show.mockResolvedValueOnce(request('needs_operator')).mockResolvedValueOnce(request('needs_operator')).mockResolvedValue(request('proposed', proposal()))
    const voice = await recordAndSend()
    clock.advance(0)
    await flushPromises()
    expect(voice.phase).toBe('needs_operator')
    clock.advance(pollProcessingMs)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
    clock.advance(pollOperatorMs - pollProcessingMs)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(2)
    clock.advance(pollOperatorMs)
    await flushPromises()
    expect(voice.phase).toBe('proposal')
  })

  it('a recording under one second is not uploaded and shows the too-short hint', async () => {
    const voice = await recordAndSend(900)
    expect(voice.phase).toBe('error')
    expect(voice.problem).toBe('too_short')
    expect(client.upload).not.toHaveBeenCalled()
  })

  it('a failed upload can be retried with the same idempotency key; 429 is too_many', async () => {
    client.upload.mockRejectedValueOnce(new ApiError('network', 0)).mockRejectedValueOnce(new ApiError('voice.too_many', 429))
    const voice = await recordAndSend()
    expect(voice.problem).toBe('upload_failed')
    expect(voice.canRetry).toBe(true)
    await voice.retry()
    expect(voice.problem).toBe('too_many')
    await voice.retry()
    expect(voice.phase).toBe('processing')
    expect(client.upload.mock.calls.map((c) => (c as unknown as [{ idempotencyKey: string }])[0].idempotencyKey)).toEqual(['key-1', 'key-1', 'key-1'])
  })

  it('ignores a stale choose response after a newer one', async () => {
    client.show.mockResolvedValue(request('proposed', proposal()))
    const voice = await recordAndSend()
    clock.advance(0)
    await flushPromises()
    let first: (p: AppProposal) => void = () => undefined
    client.choose.mockImplementationOnce(() => new Promise<AppProposal>((r) => (first = r)))
    const pending = voice.choose('l2', 'm1')
    voice.chooseSeq += 1
    first(proposal({ subtotal: 1 }))
    await pending
    expect(voice.proposal?.subtotal).toBe(24000)
  })

  it('signing out and in as another user leaves nothing of the first', async () => {
    client.show.mockResolvedValue(request('proposed', proposal()))
    const voice = useVoiceOrderStore()
    voice.syncOwner('user:ali')
    await recordAndSend()
    clock.advance(0)
    await flushPromises()
    expect(voice.proposal).not.toBeNull()
    voice.syncOwner('guest')
    voice.syncOwner('user:zara')
    expect(voice.proposal).toBeNull()
    expect(voice.requestId).toBeNull()
    expect(voice.phase).toBe('idle')
    clock.advance(10000)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
  })
})

const customer: Me = { id: 'u1', username: null, full_name: 'Ali', phone: '+998901234567', roles: ['customer'], locale: 'uz' } as unknown as Me

async function mountHome(signedIn = true, locale = 'uz') {
  const pinia = createPinia()
  setActivePinia(pinia)
  useFlagsStore().apply('voice.orders', true)
  const session = useSessionStore()
  if (signedIn) session.$patch({ status: 'signed_in', me: customer })
  else session.$patch({ status: 'signed_out', me: null })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: HomeVoice },
      { path: '/cart', name: 'customer-cart', component: { template: '<div data-test="cart-page" />' } },
      { path: '/orders/:id', name: 'customer-order', component: { template: '<div data-test="order-page" />' } },
      { path: '/account/sign-in', name: 'customer-sign-in', component: { template: '<div />' } }
    ]
  })
  await router.push('/')
  const i18n = createI18n({ legacy: false, locale, fallbackLocale, messages })
  const wrapper = mount({ template: '<router-view />' }, { global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs: { 'q-icon': true, 'q-spinner': true } }, attachTo: document.body })
  await flushPromises()
  return { wrapper, router }
}

function pointer(type: string, x = 0, y = 0) {
  return new PointerEvent(type, { clientX: x, clientY: y, pointerId: 1, bubbles: true })
}

async function tapMic(button: Element) {
  button.dispatchEvent(pointer('pointerdown'))
  await flushPromises()
  clock.advance(120)
  button.dispatchEvent(pointer('pointerup'))
  button.dispatchEvent(pointer('pointerleave'))
  button.dispatchEvent(new MouseEvent('click', { bubbles: true }))
  await flushPromises()
}

describe('home microphone', () => {
  it('signed-out customers get a sign-in prompt instead of a working mic', async () => {
    const { wrapper } = await mountHome(false)
    expect(wrapper.get('button.mic__button').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('Ovozli buyurtma uchun kiring')
    expect(wrapper.get('[data-test="voice-sign-in"]').attributes('href')).toBe('/account/sign-in')
    wrapper.unmount()
  })

  it.each([
    ['not_allowed', { getUserMedia: () => Promise.reject(domError('NotAllowedError')) }, 'Mikrofonga ruxsat berilmagan'],
    ['no_microphone', { getUserMedia: () => Promise.reject(domError('NotFoundError')) }, 'Mikrofon topilmadi'],
    ['insecure', { isSecureContext: false }, 'xavfsiz (https)'],
    ['unsupported', { MediaRecorder: undefined }, 'Telegram botimizga ovozli xabar']
  ] as const)('explains %s on the page', async (_code, overrides, text) => {
    const { wrapper } = await mountHome()
    install(overrides as Partial<RecorderEnv>)
    await wrapper.get('button.mic__button').element.dispatchEvent(pointer('pointerdown'))
    await flushPromises()
    expect(wrapper.find('.mic--error').exists()).toBe(true)
    expect(wrapper.text()).toContain(text)
    wrapper.unmount()
  })

  it('a tap keeps recording after release; Yuborish in the banner uploads', async () => {
    const { wrapper } = await mountHome()
    expect(wrapper.text()).toContain('Bosing va gapiring')
    const button = wrapper.get('button.mic__button').element
    await tapMic(button)
    expect(wrapper.find('.mic--recording').exists()).toBe(true)
    expect(client.upload).not.toHaveBeenCalled()
    expect(document.body.querySelector('[data-test="mic-float"]')?.textContent).toContain('Yozilmoqda — gapiring. Tugagach «Yuborish»ni bosing.')
    clock.advance(3000)
    document.body.querySelector<HTMLButtonElement>('[data-test="mic-float-send"]')?.click()
    await flushPromises()
    expect(client.upload).toHaveBeenCalledTimes(1)
    expect(document.body.querySelector('[data-test="mic-float"]')).toBeNull()
    wrapper.unmount()
  })

  it('a tap then a second tap on the mic uploads; Bekor qilish in the banner sends nothing', async () => {
    const { wrapper } = await mountHome()
    const button = wrapper.get('button.mic__button').element
    await tapMic(button)
    clock.advance(2000)
    document.body.querySelector<HTMLButtonElement>('[data-test="mic-float-cancel"]')?.click()
    await flushPromises()
    expect(wrapper.find('.mic--idle').exists()).toBe(true)
    expect(client.upload).not.toHaveBeenCalled()
    expect(track.stop).toHaveBeenCalled()

    await tapMic(button)
    clock.advance(2000)
    await tapMic(button)
    expect(client.upload).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('two quick taps under a second upload nothing and show the too-short hint', async () => {
    const { wrapper } = await mountHome()
    const button = wrapper.get('button.mic__button').element
    await tapMic(button)
    clock.advance(300)
    await tapMic(button)
    expect(wrapper.find('.mic--error').exists()).toBe(true)
    expect(wrapper.text()).toContain('Juda qisqa. Tugmani bosing, gapiring, keyin «Yuborish»ni bosing.')
    expect(client.upload).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('leaving the page during a latched recording releases the microphone', async () => {
    const { wrapper } = await mountHome()
    await tapMic(wrapper.get('button.mic__button').element)
    wrapper.unmount()
    await flushPromises()
    expect(track.stop).toHaveBeenCalled()
    expect(client.upload).not.toHaveBeenCalled()
    expect(useVoiceOrderStore().phase).toBe('idle')
  })

  it('hold and release uploads; slide away cancels', async () => {
    const { wrapper } = await mountHome()
    const button = wrapper.get('button.mic__button').element

    button.dispatchEvent(pointer('pointerdown', 10, 10))
    await flushPromises()
    expect(wrapper.find('.mic--recording').exists()).toBe(true)
    button.dispatchEvent(pointer('pointermove', 150, 10))
    await flushPromises()
    expect(wrapper.find('.mic--idle').exists()).toBe(true)
    button.dispatchEvent(pointer('pointerup', 150, 10))
    await flushPromises()
    expect(client.upload).not.toHaveBeenCalled()

    button.dispatchEvent(pointer('pointerdown'))
    await flushPromises()
    clock.advance(1500)
    button.dispatchEvent(pointer('pointerup'))
    await flushPromises()
    expect(client.upload).toHaveBeenCalledTimes(1)
    expect(wrapper.get('[data-test="voice-sheet"]').text()).toContain('Eshitdim, bir daqiqa…')
    wrapper.unmount()
  })

  it('Space held on the button records and releasing sends', async () => {
    const { wrapper } = await mountHome()
    const button = wrapper.get('button.mic__button')
    await button.trigger('keydown', { key: ' ' })
    await flushPromises()
    clock.advance(1000)
    await button.trigger('keyup', { key: ' ' })
    await flushPromises()
    expect(client.upload).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('shows a retry button after a failed upload and the operator notice while waiting', async () => {
    client.upload.mockRejectedValueOnce(new ApiError('network', 0))
    client.show.mockResolvedValue(request('needs_operator'))
    const { wrapper } = await mountHome()
    const button = wrapper.get('button.mic__button').element
    button.dispatchEvent(pointer('pointerdown'))
    await flushPromises()
    clock.advance(1000)
    button.dispatchEvent(pointer('pointerup'))
    await flushPromises()
    expect(wrapper.text()).toContain('Ovozni yuborib boʻlmadi')
    await wrapper.get('[data-test="voice-retry"]').trigger('click')
    await flushPromises()
    clock.advance(0)
    await flushPromises()
    expect(wrapper.get('[data-test="voice-operator"]').text()).toContain('Operator buyurtmangizni tekshiryapti')
    wrapper.unmount()
  })

  it('the proposal sheet lists lines, lets the customer choose and adds to the cart', async () => {
    client.show.mockResolvedValue(request('proposed', proposal()))
    client.choose.mockResolvedValue(proposal({
      lines: [proposal().lines[0]!, { ...proposal().lines[1]!, status: 'sure', product_id: 'm1', name: 'Sut 1 l', line_total: 11000, qty_text: '1 dona', choices: [] }],
      subtotal: 35000, total: 45000, unresolved: 0
    }))
    const { wrapper, router } = await mountHome()
    const button = wrapper.get('button.mic__button').element
    button.dispatchEvent(pointer('pointerdown'))
    await flushPromises()
    clock.advance(1000)
    button.dispatchEvent(pointer('pointerup'))
    await flushPromises()
    clock.advance(0)
    await flushPromises()
    const sheet = wrapper.get('[data-test="voice-sheet"]')
    expect(sheet.text()).toContain('Kartoshka')
    expect(sheet.text()).toContain('2 kg')
    expect(sheet.text()).toContain('24 000')
    expect(sheet.text()).toContain('Qaysi biri?')
    expect(wrapper.get('[data-test="voice-total"]').text()).toContain('34 000')
    await wrapper.get('[data-test="voice-choice-m1"]').trigger('click')
    await flushPromises()
    expect(client.choose).toHaveBeenCalledWith('pr1', 'l2', 'm1', 'uz')
    expect(wrapper.get('[data-test="voice-total"]').text()).toContain('45 000')
    expect(wrapper.find('[data-test="voice-choice-m1"]').exists()).toBe(false)
    const reload = vi.spyOn(useCartStore(), 'load').mockResolvedValue(undefined)
    const add = wrapper.get('[data-test="voice-to-cart"]')
    expect(add.text()).toContain('Savatga qoʻshish')
    await add.trigger('click')
    await flushPromises()
    expect(client.toCart).toHaveBeenCalledWith('pr1')
    expect(reload).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.name).toBe('customer-cart')
    wrapper.unmount()
  })

  it('a failed add to cart keeps the sheet open with an error', async () => {
    client.show.mockResolvedValue(request('proposed', proposal()))
    client.toCart.mockRejectedValue(new ApiError('network', 0))
    const { wrapper, router } = await mountHome()
    const button = wrapper.get('button.mic__button').element
    button.dispatchEvent(pointer('pointerdown'))
    await flushPromises()
    clock.advance(1000)
    button.dispatchEvent(pointer('pointerup'))
    await flushPromises()
    clock.advance(0)
    await flushPromises()
    await wrapper.get('[data-test="voice-to-cart"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('customer-home')
    expect(wrapper.find('[data-test="voice-action-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(true)
    wrapper.unmount()
  })
})

async function holdAndRelease(wrapper: Awaited<ReturnType<typeof mountHome>>['wrapper']) {
  const button = wrapper.get('button.mic__button').element
  button.dispatchEvent(pointer('pointerdown'))
  await flushPromises()
  clock.advance(1000)
  button.dispatchEvent(pointer('pointerup'))
  await flushPromises()
}

describe('review fixes', () => {
  it('unmounting the home stops polling and remounting resumes it', async () => {
    client.show.mockResolvedValue(request('received'))
    const first = await mountHome()
    await holdAndRelease(first.wrapper)
    clock.advance(0)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
    first.wrapper.unmount()
    expect(clock.timers).toHaveLength(0)
    clock.advance(60000)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
    const voice = useVoiceOrderStore()
    expect(voice.requestId).toBe('r1')
    await voice.attach()
    clock.advance(0)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(2)
  })

  it('a 4xx while polling stops the poll and shows poll_failed; 5xx backs off and keeps going', async () => {
    client.show.mockRejectedValueOnce(new ApiError('server', 503)).mockRejectedValueOnce(new ApiError('voice.not_found', 404))
    const { wrapper } = await mountHome()
    await holdAndRelease(wrapper)
    clock.advance(0)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
    clock.advance(pollProcessingMs)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
    clock.advance(pollProcessingMs * 2)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('Natijani olib boʻlmadi.')
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(false)
    clock.advance(60000)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('on mount restores the open proposal from /current and shows the ready banner', async () => {
    client.current.mockResolvedValue(request('proposed', proposal()))
    const { wrapper } = await mountHome()
    expect(client.current).toHaveBeenCalledWith('uz')
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(false)
    const banner = wrapper.get('[data-test="voice-banner-ready"]')
    expect(banner.text()).toContain('Buyurtmangiz tayyor — koʻrish')
    await banner.trigger('click')
    expect(wrapper.get('[data-test="voice-sheet"]').text()).toContain('Kartoshka')
    expect(wrapper.find('[data-test="voice-banner-ready"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('closing the proposal sheet keeps the proposal behind the banner', async () => {
    client.show.mockResolvedValue(request('proposed', proposal()))
    const { wrapper } = await mountHome()
    await holdAndRelease(wrapper)
    clock.advance(0)
    await flushPromises()
    await wrapper.get('[data-test="voice-close"]').trigger('click')
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="voice-banner-ready"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('shows the operator reply with its time', async () => {
    client.current.mockResolvedValue({ ...request('needs_operator'), operator_message: { text: 'Kartoshka tugadi, piyoz olasizmi?', at: '2026-11-23T10:05:00Z' } })
    const { wrapper } = await mountHome()
    await wrapper.get('[data-test="voice-banner-waiting"]').trigger('click')
    const message = wrapper.get('[data-test="voice-operator-message"]')
    expect(message.text()).toContain('Kartoshka tugadi, piyoz olasizmi?')
    expect(message.text()).toContain('15:05')
    wrapper.unmount()
  })

  it('shows the operator message on a discarded request', async () => {
    client.show.mockResolvedValue({ ...request('discarded'), operator_message: { text: 'Uzr, bugun yopiqmiz.', at: '2026-11-23T10:05:00Z' } })
    const { wrapper } = await mountHome()
    await holdAndRelease(wrapper)
    clock.advance(0)
    await flushPromises()
    expect(wrapper.get('[data-test="voice-closed"]').text()).toContain('Uzr, bugun yopiqmiz.')
    wrapper.unmount()
  })

  it('the sheet takes focus, traps Tab, closes on Escape and returns focus to the mic', async () => {
    client.show.mockResolvedValue(request('proposed', proposal()))
    const { wrapper } = await mountHome()
    const mic = wrapper.get('button.mic__button').element as HTMLButtonElement
    mic.focus()
    await holdAndRelease(wrapper)
    clock.advance(0)
    await flushPromises()
    const sheet = wrapper.get('[data-test="voice-sheet"]')
    expect(sheet.element.contains(document.activeElement)).toBe(true)
    const last = wrapper.get('[data-test="voice-ask-operator"]').element as HTMLButtonElement
    last.focus()
    await sheet.trigger('keydown', { key: 'Tab' })
    expect(sheet.element.contains(document.activeElement)).toBe(true)
    expect(document.activeElement).not.toBe(last)
    await sheet.trigger('keydown', { key: 'Escape' })
    await flushPromises()
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(false)
    expect(document.activeElement).toBe(mic)
    wrapper.unmount()
  })

  it('releasing while the permission prompt is open says the permission is granted', async () => {
    let grant: (s: MediaStream) => void = () => undefined
    const { wrapper } = await mountHome()
    install({ getUserMedia: () => new Promise<MediaStream>((r) => (grant = r)) })
    const button = wrapper.get('button.mic__button').element
    button.dispatchEvent(pointer('pointerdown'))
    await flushPromises()
    clock.advance(4000)
    button.dispatchEvent(pointer('pointerup'))
    await flushPromises()
    grant(fakeStream().stream)
    await flushPromises()
    expect(wrapper.text()).toContain('Ruxsat berildi — endi tugmani bosing va gapiring')
    expect(client.upload).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('a tap while the permission prompt is open keeps recording once access is granted', async () => {
    let grant: (s: MediaStream) => void = () => undefined
    const { wrapper } = await mountHome()
    install({ getUserMedia: () => new Promise<MediaStream>((r) => (grant = r)) })
    const button = wrapper.get('button.mic__button').element
    await tapMic(button)
    clock.advance(5000)
    grant(fakeStream().stream)
    await flushPromises()
    expect(useVoiceOrderStore().phase).toBe('recording')
    clock.advance(2000)
    await tapMic(button)
    expect(client.upload).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('a recording nobody could hear returns to the mic with the not-heard hint and the next tap records again', async () => {
    client.show.mockResolvedValue({ ...request('discarded'), reason: 'not_heard', transcript: null })
    const { wrapper } = await mountHome()
    await holdAndRelease(wrapper)
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(true)
    clock.advance(0)
    await flushPromises()
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(false)
    expect(wrapper.find('.mic--error').exists()).toBe(true)
    expect(wrapper.text()).toContain('Eshitilmadi. Tugmani bosib, balandroq ayting.')
    const voice = useVoiceOrderStore()
    expect(voice.requestId).toBeNull()
    clock.advance(60000)
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
    await tapMic(wrapper.get('button.mic__button').element)
    expect(voice.phase).toBe('recording')
    expect(voice.problem).toBeNull()
    expect(wrapper.text()).not.toContain('Eshitilmadi')
    wrapper.unmount()
  })

  it('a discarded request without a reason still shows the closed notice', async () => {
    const plain = request('discarded')
    delete plain.reason
    client.show.mockResolvedValue(plain)
    const { wrapper } = await mountHome()
    await holdAndRelease(wrapper)
    clock.advance(0)
    await flushPromises()
    expect(wrapper.find('[data-test="voice-closed"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('lists phrases the shop could not match under the lines with an operator action, and nothing when there are none', async () => {
    client.show.mockResolvedValue(request('proposed', proposal({ not_found: ['qora murch', 'zira'] })))
    const { wrapper } = await mountHome()
    await holdAndRelease(wrapper)
    clock.advance(0)
    await flushPromises()
    const block = wrapper.get('[data-test="voice-not-found"]')
    expect(block.text()).toContain('Topilmadi: qora murch, zira. Ularni qidiruvdan qoʻshishingiz yoki operatordan soʻrashingiz mumkin.')
    await block.get('[data-test="voice-not-found-operator"]').trigger('click')
    await flushPromises()
    expect(client.askOperator).toHaveBeenCalledWith('pr1')
    wrapper.unmount()

    for (const prop of [proposal(), proposal({ not_found: [] })]) {
      client.show.mockResolvedValue(request('proposed', prop))
      const next = await mountHome()
      await holdAndRelease(next.wrapper)
      clock.advance(0)
      await flushPromises()
      expect(next.wrapper.find('[data-test="voice-lines"]').exists()).toBe(true)
      expect(next.wrapper.find('[data-test="voice-not-found"]').exists()).toBe(false)
      next.wrapper.unmount()
    }
  })

  it('blur during a keyboard hold cancels without sending', async () => {
    const { wrapper } = await mountHome()
    const button = wrapper.get('button.mic__button')
    await button.trigger('keydown', { key: ' ' })
    await flushPromises()
    clock.advance(1000)
    await button.trigger('blur')
    await flushPromises()
    await button.trigger('keyup', { key: ' ' })
    await flushPromises()
    expect(client.upload).not.toHaveBeenCalled()
    expect(wrapper.find('.mic--idle').exists()).toBe(true)
    wrapper.unmount()
  })

  it('uses the mime the recorder reports', async () => {
    class ReportingRecorder extends FakeRecorder {
      mimeType = 'audio/mp4;codecs=mp4a'
    }
    const { env } = makeEnv(clock, { MediaRecorder: ReportingRecorder })
    const rec = createRecorder(env)
    await rec.start()
    clock.advance(1000)
    expect((await rec.stop()).mime).toBe('audio/mp4')
  })

  it.each([
    ['voice.audio_invalid', 'bad_format'],
    ['voice.idempotency_invalid', 'failed']
  ])('maps %s to %s', async (code, problem) => {
    client.upload.mockRejectedValueOnce(new ApiError(code, 422))
    const voice = useVoiceOrderStore()
    await voice.startRecording()
    clock.advance(1000)
    await voice.stopRecording()
    await flushPromises()
    expect(voice.problem).toBe(problem)
  })
})

describe('one-tap voice order', () => {
  const sure = (): AppProposal =>
    proposal({
      lines: [
        { ...proposal().lines[0]!, photo: { thumb_url: '/api/files/photos/ph1/thumb' } },
        { line_id: 'l3', phrase: 'zzz', status: 'unknown', product_id: null, name: null, qty: null, qty_text: null, unit: null, line_total: null, choices: [] }
      ],
      unresolved: 0,
      unknown: 1,
      can_confirm: true,
      revision: 'rev1'
    })

  async function openSheet(prop: AppProposal) {
    client.show.mockResolvedValue(request('proposed', prop))
    const mounted = await mountHome()
    await holdAndRelease(mounted.wrapper)
    clock.advance(0)
    await flushPromises()
    return mounted
  }

  it('shows the photo, the unclear item and a big confirm button that places the order', async () => {
    const { wrapper, router } = await openSheet(sure())
    const sheet = wrapper.get('[data-test="voice-sheet"]')
    expect(sheet.find('img.vsheet__photo').attributes('src')).toBe('/api/files/photos/ph1/thumb')
    expect(sheet.text()).toContain('Tushunmadim: zzz')
    const confirm = wrapper.get('[data-test="voice-confirm"]')
    expect(confirm.text()).toContain('Ha, buyurtma beraman')
    expect(wrapper.get('[data-test="voice-to-cart"]').text()).toContain('Savatda oʻzgartirish')
    await confirm.trigger('click')
    await flushPromises()
    expect(client.confirm).toHaveBeenCalledWith('pr1', 34000, 'rev1')
    const placed = wrapper.get('[data-test="voice-placed"]')
    expect(placed.text()).toContain('Buyurtma № 77 qabul qilindi')
    expect(placed.text()).toContain('34 000')
    await wrapper.get('[data-test="voice-view-order"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('customer-order')
    expect(router.currentRoute.value.params.id).toBe('o1')
    expect(useVoiceOrderStore().phase).toBe('idle')
    wrapper.unmount()
  })

  it('offers only the cart when one-tap is not possible', async () => {
    const { wrapper } = await openSheet(proposal({ can_confirm: false }))
    expect(wrapper.find('[data-test="voice-confirm"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="voice-to-cart"]').text()).toContain('Savatga qoʻshish')
    wrapper.unmount()
  })

  it('a refused confirm shows the reason and keeps the sheet', async () => {
    client.confirm.mockRejectedValue(new ApiError('proposal.refused', 409, 'refused', { reason: 'order.prepayment_required' }))
    const { wrapper } = await openSheet(sure())
    await wrapper.get('[data-test="voice-confirm"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="voice-action-error"]').text()).toBe(messages.uz.errors.order.prepayment_required)
    expect(wrapper.find('[data-test="voice-placed"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="voice-confirm"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('removes a line, and cancel closes the request', async () => {
    client.remove.mockResolvedValue(proposal({ lines: [sure().lines[0]!], unresolved: 0, unknown: 0, can_confirm: true, revision: 'rev2' }))
    const { wrapper } = await openSheet(sure())
    await wrapper.get('[data-test="voice-remove-l3"]').trigger('click')
    await flushPromises()
    expect(client.remove).toHaveBeenCalledWith('pr1', 'l3', 'uz')
    expect(wrapper.get('[data-test="voice-sheet"]').text()).not.toContain('zzz')
    await wrapper.get('[data-test="voice-cancel"]').trigger('click')
    await flushPromises()
    expect(client.cancel).toHaveBeenCalledWith('pr1')
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(false)
    expect(useVoiceOrderStore().phase).toBe('idle')
    wrapper.unmount()
  })

  it('asking for an operator switches to the waiting state and keeps polling', async () => {
    const { wrapper } = await openSheet(sure())
    client.show.mockResolvedValue(request('needs_operator'))
    await wrapper.get('[data-test="voice-ask-operator"]').trigger('click')
    await flushPromises()
    clock.advance(0)
    await flushPromises()
    expect(client.askOperator).toHaveBeenCalledWith('pr1')
    expect(wrapper.find('[data-test="voice-operator"]').exists()).toBe(true)
    await wrapper.get('[data-test="voice-try-again"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="voice-sheet"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('reads the order aloud once when it appears, replays on the button and hides the button when unavailable', async () => {
    const plays: string[] = []
    class FakeAudio {
      onended: (() => void) | null = null
      onerror: (() => void) | null = null
      constructor(readonly src: string) {}
      play() { plays.push(this.src); return Promise.resolve() }
      pause() { return undefined }
    }
    vi.stubGlobal('Audio', FakeAudio)
    const create = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:speech')
    const revoke = vi.spyOn(URL, 'revokeObjectURL').mockReturnValue(undefined)
    client.speech.mockResolvedValue(new Blob(['mp3'], { type: 'audio/mpeg' }))
    const { wrapper } = await openSheet(sure())
    await flushPromises()
    expect(client.speech).toHaveBeenCalledWith('pr1', 'uz')
    expect(plays).toEqual(['blob:speech'])
    const listen = wrapper.get('[data-test="voice-listen"]')
    expect(listen.attributes('aria-pressed')).toBe('true')
    await listen.trigger('click')
    expect(listen.attributes('aria-pressed')).toBe('false')
    await listen.trigger('click')
    await flushPromises()
    expect(plays).toHaveLength(2)
    wrapper.unmount()
    expect(revoke).toHaveBeenCalled()
    create.mockRestore()
    revoke.mockRestore()
    const again = await openSheet(sure())
    client.speech.mockRejectedValue(new ApiError('voice.tts_unavailable', 503))
    useVoiceOrderStore().speechMissing = false
    await useVoiceOrderStore().loadSpeech()
    await flushPromises()
    expect(again.wrapper.find('[data-test="voice-listen"]').exists()).toBe(false)
    again.wrapper.unmount()
  })
})
