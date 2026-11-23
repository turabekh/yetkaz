// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import VoicePage from '../src/ui/staff/voice/VoicePage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import { setVoiceSound, useVoiceStore } from '../src/core/stores/voice'
import type { VoiceQueue, VoiceQueueItem, VoiceRequestDetail } from '../src/core/api/voice'
import type { Me } from '../src/core/api/types'
import { replyValid, requestSource } from '../src/core/domain/voice'

const NOW = '2026-11-20T06:00:00Z'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const item = (overrides: Partial<VoiceQueueItem> = {}): VoiceQueueItem => ({
  id: 'r1', customer: { first_name: 'Zara', phone: '+998901234567' }, new_customer: false, kind: 'voice', duration_seconds: 12,
  reason: 'unknown', unknown_count: 1, line_count: 4, created_at: '2026-11-20T05:57:00Z', claimed_by: null, ...overrides
})

function queue(items: VoiceQueueItem[], version = 'v1', sound = true): VoiceQueue {
  return { items, count: items.length, version, server_now: NOW, config: { sound, attention_minutes: 2, claim_minutes: 10 } }
}

const water1 = { product_id: 'p-w1', name_uz: 'Gazli suv 1 l', name_ru: 'Газировка 1 л', unit: 'piece' as const, step: '1', price: 6000 }
const water2 = { product_id: 'p-w2', name_uz: 'Gazli suv 1,5 l', name_ru: 'Газировка 1,5 л', unit: 'piece' as const, step: '1', price: 8000 }
const potato = { product_id: 'p-pot', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg' as const, step: '0.5', price: 7000 }

const detail = (overrides: Partial<VoiceRequestDetail> = {}): VoiceRequestDetail => ({
  id: 'r1', status: 'needs_operator', kind: 'voice', duration_seconds: 12, created_at: '2026-11-20T05:57:00Z',
  transcript: 'ikki kilo kartoshka, bitta katta gazli suv, goʻshtdan bir kilo', language: 'uz', transcript_confidence: '0.9', reason: 'unknown',
  lines: [
    { item: { phrase: 'ikki kilo kartoshka' }, status: 'sure', chosen: 'p-pot', qty: '2.000', candidates: [potato] },
    { item: { phrase: 'bitta katta gazli suv' }, status: 'choice', chosen: null, qty: '1.000', candidates: [water1, water2] },
    { item: { phrase: 'goʻshtdan bir kilo' }, status: 'unknown', chosen: null, qty: '1.000', candidates: [] }
  ],
  operator_lines: null, audio_url: '/api/staff/voice/requests/r1/audio', audio_deleted_at: null, customer: { first_name: 'Zara', phone: '+998901234567' },
  new_customer: false, claimed_by: null, claimed_by_me: true, claimed_at: NOW, server_now: NOW, ...overrides
})

const beef = { id: 'p-beef', name_uz: 'Mol goʻshti, lahm', name_ru: 'Говядина', unit: 'kg', step: '0.5', is_weighed: true, price: 95000, availability: 'in', photo: null }

type Handler = (url: string, method: string, body: unknown) => Response | undefined
const calls: { url: string; method: string; body: unknown }[] = []
const mounted: { unmount: () => void }[] = []

function stubApi(handler: Handler) {
  calls.length = 0
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body = init?.body ? JSON.parse(String(init.body)) : null
    calls.push({ url, method, body })
    return handler(url, method, body) ?? json({ code: 'internal', message: 'x', fields: null }, 500)
  }))
}

function standard(state: { queue: VoiceQueue; version?: string }, extra: Handler = () => undefined): Handler {
  return (url, method, body) => {
    const custom = extra(url, method, body)
    if (custom) return custom
    if (url.endsWith('/staff/voice/queue/version')) return json({ version: state.version ?? state.queue.version, count: state.queue.count })
    if (url.endsWith('/staff/voice/queue')) return json(state.queue)
    if (url.endsWith('/requests/r1/claim')) return json(detail())
    if (url.endsWith('/requests/r1/lines')) return json(detail({ operator_lines: null }))
    if (url.endsWith('/release')) return json(detail({ claimed_by: null }))
    if (url.endsWith('/requests/r1/send')) return json({ proposal_id: 'vp1', already_sent: false, status: 'proposed' })
    if (url.includes('/staff/voice/products')) return json({ items: [beef], query: 'gosht' })
    return undefined
  }
}

async function mountPage(component: unknown = VoicePage, roles: string[] = ['operator'], path = '/staff/voice') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles, locale: 'uz', impersonator: null } as unknown as Me
  const empty = { template: '<div />' }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: empty }] })
  await router.push(path)
  const wrapper = mount(component as typeof VoicePage, {
    attachTo: document.body,
    global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' }, 'q-layout': { template: '<div><slot /></div>' }, 'q-header': { template: '<div><slot /></div>' }, 'q-toolbar': { template: '<div><slot /></div>' }, 'q-toolbar-title': { template: '<div><slot /></div>' }, 'q-page-container': { template: '<div><slot /></div>' } } }
  })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}


async function openR1(wrapper: Awaited<ReturnType<typeof mountPage>>) {
  await wrapper.get('[data-test="queue-r1"]').trigger('click')
  await flushPromises()
}

beforeEach(() => {
  setVoiceSound({ unlock: () => undefined, play: () => undefined })
})

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

const chatItem = item({ id: 'r1', kind: 'text', duration_seconds: null, reason: 'chat_message', unknown_count: 0, line_count: 0 })
const chatDetail = (overrides: Partial<VoiceRequestDetail> = {}) => detail({ kind: 'text', duration_seconds: null, audio_url: null, reason: 'chat_message', transcript: 'Yetkazib berish bormi?', lines: [], ...overrides })

function chatState() {
  return { queue: queue([chatItem, item({ id: 'r2' })]) }
}

function withClaim(state: { queue: VoiceQueue }, claim: VoiceRequestDetail, reply: (body: unknown) => Response | Promise<Response> | undefined): Handler {
  return standard(state, (url, method, body) => {
    if (url.endsWith('/requests/r1/claim')) return json(claim)
    if (url.endsWith('/requests/r1/reply') && method === 'POST') return reply(body) as Response | undefined
    return undefined
  })
}

describe('F-308 text orders in the operator console', () => {
  it('shows a subtitle per request kind', async () => {
    stubApi(standard({ queue: queue([item({ id: 'v1' }), item({ id: 't1', kind: 'text', duration_seconds: null, reason: 'unknown', line_count: 6 }), item({ id: 'c1', kind: 'text', duration_seconds: null, reason: 'chat_message', line_count: 0, unknown_count: 0 })]) }))
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="queue-v1"] [data-test="queue-sub"]').text()).toBe('Ovozli xabar · 0:12 · 1 ta noaniq')
    expect(wrapper.get('[data-test="queue-t1"] [data-test="queue-sub"]').text()).toBe('Yozma roʻyxat · 6 qator')
    expect(wrapper.get('[data-test="queue-c1"] [data-test="queue-sub"]').text()).toBe('Xabar')
  })

  it('classifies sources', () => {
    expect(requestSource({ kind: 'voice', reason: 'chat_message' })).toBe('voice')
    expect(requestSource({ kind: 'text', reason: 'unknown' })).toBe('text')
    expect(requestSource({ kind: 'text', reason: 'chat_message' })).toBe('chat')
  })

  it('shows the typed message without an audio player for a text request', async () => {
    const state = { queue: queue([item({ kind: 'text', duration_seconds: null, reason: 'unknown' })]) }
    stubApi(withClaim(state, detail({ kind: 'text', duration_seconds: null, audio_url: null, reason: 'unknown', transcript: 'kartoshka 2 kg' }), () => undefined))
    const wrapper = await mountPage()
    await openR1(wrapper)
    expect(wrapper.find('[data-test="audio-player"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="no-audio"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="transcript-label"]').text()).toBe('Yozilgan matn')
    expect(wrapper.get('[data-test="transcript"]').text()).toBe('kartoshka 2 kg')
    expect(wrapper.find('[data-test="reply-box"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="lines"]').exists()).toBe(true)
  })

  it('keeps the audio player and automatic label for voice', async () => {
    stubApi(standard({ queue: queue([item()]) }))
    const wrapper = await mountPage()
    await openR1(wrapper)
    expect(wrapper.find('[data-test="audio-player"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="transcript-label"]').text()).toBe('Matn (avtomatik)')
  })

  it('replies to a chat message, removes it from the queue and shows the notice', async () => {
    const state = chatState()
    stubApi(withClaim(state, chatDetail(), () => {
      state.queue = queue([item({ id: 'r2' })], 'v2')
      return json(chatDetail({ status: 'discarded' }))
    }))
    const wrapper = await mountPage()
    await openR1(wrapper)
    expect(wrapper.get('[data-test="transcript"]').text()).toBe('Yetkazib berish bormi?')
    expect(wrapper.find('[data-test="choose-p-beef"]').exists() || wrapper.find('[data-test="search"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="reply-send"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="reply-text"]').setValue('Ha, bor')
    expect(wrapper.get('[data-test="reply-counter"]').text()).toBe('7 / 1000')
    await wrapper.get('[data-test="reply-send"]').trigger('click')
    await flushPromises()
    const sent = calls.find((call) => call.url.endsWith('/requests/r1/reply'))
    expect(sent?.body).toEqual({ text: 'Ha, bor' })
    expect(wrapper.get('[data-test="reply-done"]').text()).toBe('Javob yuborildi. Soʻrov yopildi.')
    expect(wrapper.find('[data-test="queue-r1"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="queue-r2"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="reply-text"]').attributes('disabled')).toBeDefined()
  })

  it.each([
    [409, 'voice.claimed', 'Bu soʻrovni boshqa operator ochgan.'],
    [409, 'voice.not_waiting', 'Bu soʻrov endi kutmayapti.'],
    [409, 'voice.reply_not_chat', 'Bu soʻrovga faqat savat yuborish mumkin.'],
    [422, 'voice.reply_invalid', 'Javob 1 dan 1000 belgigacha boʻlsin.'],
    [422, 'validation.failed', 'Javob 1 dan 1000 belgigacha boʻlsin.'],
    [500, 'internal', 'Javobni yuborib boʻlmadi.']
  ])('maps a %s %s reply failure and keeps the request', async (status, code, text) => {
    stubApi(withClaim(chatState(), chatDetail(), () => json({ code, message: 'x', fields: code === 'voice.claimed' ? { claimed_by: 'Sam' } : null }, status)))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="reply-text"]').setValue('Ha')
    await wrapper.get('[data-test="reply-send"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="reply-error"]').text()).toBe(text)
    expect(wrapper.find('[data-test="reply-done"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="queue-r1"]').exists()).toBe(true)
    expect((wrapper.get('[data-test="reply-text"]').element as HTMLTextAreaElement).value).toBe('Ha')
  })

  it('keeps a replied message with products open and editable', async () => {
    stubApi(withClaim(chatState(), chatDetail(), () => json(chatDetail({ status: 'needs_operator' }))))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="reply-text"]').setValue('Ha, bor')
    await wrapper.get('[data-test="reply-send"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="reply-kept-open"]').text()).toBe('Javob yuborildi. Xabarda mahsulotlar bor: savatni tuzib, mijozga yuboring.')
    expect(wrapper.find('[data-test="reply-done"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="queue-r1"]').exists()).toBe(true)
    expect(useVoiceStore().readOnly).toBe(false)
  })

  it('does not send a blank reply', async () => {
    stubApi(withClaim(chatState(), chatDetail(), () => json(chatDetail({ status: 'discarded' }))))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="reply-text"]').setValue('   ')
    expect(wrapper.get('[data-test="reply-send"]').attributes('disabled')).toBeDefined()
    await useVoiceStore().reply('   ')
    expect(calls.some((call) => call.url.endsWith('/reply'))).toBe(false)
    expect(replyValid('x'.repeat(1001))).toBe(false)
  })

  it('is read only while the reply is in flight', async () => {
    let release: (response: Response) => void = () => undefined
    stubApi(withClaim(chatState(), chatDetail({ lines: [{ item: { phrase: 'kartoshka' }, status: 'sure', chosen: 'p-pot', qty: '1.000', candidates: [potato] }] }), () => new Promise<Response>((resolve) => { release = resolve })))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="reply-text"]').setValue('Ha')
    await wrapper.get('[data-test="reply-send"]').trigger('click')
    await flushPromises()
    const store = useVoiceStore()
    expect(store.readOnly).toBe(true)
    expect(wrapper.get('[data-test="qty-up"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="reply-text"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="dismiss"]').attributes('disabled')).toBeDefined()
    release(json(chatDetail({ status: 'discarded' })))
    await flushPromises()
    expect(store.replyState).toBe('done')
  })

  it('leaves the lines editor usable on a chat message', async () => {
    stubApi(withClaim(chatState(), chatDetail({ lines: [{ item: { phrase: 'kartoshka' }, status: 'sure', chosen: 'p-pot', qty: '1.000', candidates: [potato] }] }), () => undefined))
    const wrapper = await mountPage()
    await openR1(wrapper)
    expect(wrapper.get('[data-test="qty-up"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.get('[data-test="send"]').attributes('disabled')).toBeUndefined()
  })
})
