// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import VoicePage from '../src/ui/staff/voice/VoicePage.vue'
import StaffLayout from '../src/ui/staff/StaffLayout.vue'
import { messages } from '../src/core/i18n'
import { routes } from '../src/router/routes'
import { useSessionStore } from '../src/core/stores/session'
import { setVoiceSound, useVoiceStore } from '../src/core/stores/voice'
import { draftFromDetail, draftSummary, needsAttention, newRequestIds } from '../src/core/domain/voice'
import type { VoiceQueue, VoiceQueueItem, VoiceRequestDetail } from '../src/core/api/voice'
import type { Me } from '../src/core/api/types'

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
const beeps = { unlock: 0, play: 0 }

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
  beeps.unlock = 0
  beeps.play = 0
  setVoiceSound({ unlock: () => { beeps.unlock += 1 }, play: () => { beeps.play += 1 } })
})

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('voice console rules', () => {
  it('detects only ids that were not in the previous queue', () => {
    expect(newRequestIds(null, [item()])).toEqual([])
    expect(newRequestIds(['r1'], [item(), item({ id: 'r2' })])).toEqual(['r2'])
  })
  it('flags requests older than the attention minutes', () => {
    const now = Date.parse(NOW)
    expect(needsAttention('2026-11-20T05:58:30Z', now, 2)).toBe(false)
    expect(needsAttention('2026-11-20T05:57:59Z', now, 2)).toBe(true)
  })
  it('builds the draft from matcher lines and sums only resolved lines', () => {
    const lines = draftFromDetail(detail())
    expect(lines.map((line) => line.product?.product_id ?? null)).toEqual(['p-pot', null, null])
    expect(draftSummary(lines)).toEqual({ ready: 1, unresolved: 2, total: 14000 })
  })
  it('gates /staff/voice to operator, owner and admin', () => {
    const staff = routes.find((route) => route.path === '/staff')
    const voice = staff?.children?.find((route) => route.path === 'voice')
    expect(voice?.meta?.roles).toEqual(['operator', 'owner', 'admin'])
  })
})

describe('voice console queue', () => {
  it('shows each request with age, subtitle and the orange attention mark after the attention minutes', async () => {
    stubApi(standard({ queue: queue([item(), item({ id: 'r2', customer: { first_name: null, phone: '+998907654321' }, new_customer: true, unknown_count: 0, duration_seconds: 21, created_at: '2026-11-20T05:59:00Z' }), item({ id: 'r3', kind: 'text', line_count: 6, unknown_count: 0, created_at: NOW })]) }))
    const wrapper = await mountPage()
    const first = wrapper.get('[data-test="queue-r1"]')
    expect(first.text()).toContain('Zara')
    expect(first.get('[data-test="queue-age"]').text()).toBe('3 daqiqa')
    expect(first.get('[data-test="queue-age"]').classes()).toContain('voice__age--late')
    expect(first.get('[data-test="queue-sub"]').text()).toBe('Ovozli xabar · 0:12 · 1 ta noaniq')
    const second = wrapper.get('[data-test="queue-r2"]')
    expect(second.text()).toContain('+998907654321')
    expect(second.get('[data-test="queue-age"]').classes()).not.toContain('voice__age--late')
    expect(second.get('[data-test="queue-sub"]').text()).toBe('Ovozli xabar · 0:21 · yangi mijoz')
    expect(wrapper.get('[data-test="queue-r3"] [data-test="queue-sub"]').text()).toBe('Yozma roʻyxat · 6 qator')
    expect(wrapper.get('[data-test="queue-r3"] [data-test="queue-age"]').text()).toBe('hozir')
    expect(wrapper.get('[data-test="voice-waiting"]').text()).toBe('3 ta kutmoqda')
  })

  it('recomputes age on the 30 s clock using the server offset', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'setTimeout', 'clearTimeout', 'Date'] })
    vi.setSystemTime(new Date('2026-11-20T09:00:00Z'))
    stubApi(standard({ queue: queue([item({ created_at: '2026-11-20T05:59:00Z' })]) }))
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="queue-age"]').text()).toBe('1 daqiqa')
    expect(wrapper.get('[data-test="queue-age"]').classes()).not.toContain('voice__age--late')
    vi.advanceTimersByTime(90000)
    await flushPromises()
    expect(wrapper.get('[data-test="queue-age"]').text()).toBe('2 daqiqa')
    expect(wrapper.get('[data-test="queue-age"]').classes()).toContain('voice__age--late')
  })

  it('shows loading, empty and error states', async () => {
    stubApi(() => undefined)
    const failed = await mountPage()
    expect(failed.find('[data-test="voice-error"]').exists()).toBe(true)
    stubApi(standard({ queue: queue([]) }))
    await failed.get('[data-test="voice-retry"]').trigger('click')
    await flushPromises()
    expect(failed.find('[data-test="voice-empty"]').exists()).toBe(true)
  })

  it('a new request appears on the 10 s version poll and beeps once when sound is on and audio unlocked', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const state = { queue: queue([item()]) }
    stubApi(standard(state))
    const wrapper = await mountPage()
    window.dispatchEvent(new Event('pointerdown'))
    expect(beeps.unlock).toBe(1)
    state.queue = queue([item(), item({ id: 'r2' })], 'v2')
    vi.advanceTimersByTime(10000)
    await flushPromises()
    expect(wrapper.find('[data-test="queue-r2"]').exists()).toBe(true)
    expect(beeps.play).toBe(1)
    vi.advanceTimersByTime(10000)
    await flushPromises()
    expect(beeps.play).toBe(1)
  })

  it('does not beep when the sound setting is off', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const state = { queue: queue([item()], 'v1', false) }
    stubApi(standard(state))
    const wrapper = await mountPage()
    window.dispatchEvent(new Event('pointerdown'))
    state.queue = queue([item(), item({ id: 'r2' })], 'v2', false)
    vi.advanceTimersByTime(10000)
    await flushPromises()
    expect(wrapper.find('[data-test="queue-r2"]').exists()).toBe(true)
    expect(beeps.play).toBe(0)
  })

  it('does not beep before a user gesture unlocked audio', async () => {
    const state = { queue: queue([item()]) }
    stubApi(standard(state))
    await mountPage()
    const store = useVoiceStore()
    state.queue = queue([item(), item({ id: 'r2' })], 'v2')
    await store.checkVersion()
    expect(store.items).toHaveLength(2)
    expect(beeps.play).toBe(0)
  })

  it('keeps the newer queue when an older load answers late', async () => {
    stubApi(standard({ queue: queue([item()]) }))
    await mountPage()
    const store = useVoiceStore()
    const pending: ((value: Response) => void)[] = []
    let first = true
    vi.stubGlobal('fetch', vi.fn(() => {
      if (first) { first = false; return new Promise<Response>((resolve) => { pending.push(resolve) }) }
      return Promise.resolve(json(queue([item(), item({ id: 'r2' })], 'v2')))
    }))
    const release = (value: Response) => pending[0]?.(value)
    const slow = store.load()
    await store.load()
    release(json(queue([], 'v0')))
    await slow
    expect(store.queue?.version).toBe('v2')
  })

  it('shows the nav item with the waiting count badge for operators', async () => {
    stubApi(standard({ queue: queue([item(), item({ id: 'r2' }), item({ id: 'r3' })]) }))
    const wrapper = await mountPage(StaffLayout, ['operator'], '/staff')
    expect(wrapper.get('[data-test="nav-voice"]').text()).toContain('Ovozli buyurtmalar')
    expect(wrapper.get('[data-test="nav-voice-badge"]').text()).toBe('3')
  })

  it('hides the nav item from pickers', async () => {
    stubApi(standard({ queue: queue([item()]) }))
    const wrapper = await mountPage(StaffLayout, ['picker'])
    expect(wrapper.find('[data-test="nav-voice"]').exists()).toBe(false)
    expect(calls.some((call) => call.url.includes('/staff/voice'))).toBe(false)
  })
})

describe('voice console request', () => {
  it('claims on open and shows audio player, speed toggle, transcript, lines with candidates and states', async () => {
    stubApi(standard({ queue: queue([item()]) }))
    const wrapper = await mountPage()
    await openR1(wrapper)
    expect(calls.find((call) => call.url.endsWith('/requests/r1/claim'))?.body).toEqual({ takeover: false })
    expect(wrapper.get('[data-test="audio-player"] audio').attributes('src')).toBe('/api/staff/voice/requests/r1/audio')
    expect(wrapper.get('[data-test="audio-time"]').text()).toBe('0:00 / 0:12')
    expect(wrapper.get('[data-test="audio-rate"]').text()).toBe('1×')
    await wrapper.get('[data-test="audio-rate"]').trigger('click')
    expect(wrapper.get('[data-test="audio-rate"]').text()).toBe('0,75×')
    expect(wrapper.text()).toContain('Matn (avtomatik)')
    expect(wrapper.get('[data-test="transcript"]').text()).toContain('ikki kilo kartoshka')
    const headers = wrapper.findAll('[data-test="lines"] th').map((th) => th.text()).filter(Boolean)
    expect(headers).toEqual(['Aytilgan', 'Mahsulot', 'Miqdor', 'Holat'])
    expect(wrapper.get('[data-test="line-1"] [data-test="line-state"]').text()).toBe('Aniq')
    expect(wrapper.get('[data-test="line-2"] [data-test="line-state"]').text()).toBe('Tanlov')
    expect(wrapper.get('[data-test="line-3"] [data-test="line-state"]').text()).toBe('Noaniq')
    expect(wrapper.get('[data-test="line-2"]').findAll('[data-test^="candidate-"]').map((chip) => chip.text())).toEqual(['Gazli suv 1 l', 'Gazli suv 1,5 l'])
    expect(wrapper.get('[data-test="learn-hint"]').text()).toContain('Siz tuzatgan har bir soʻz eslab qolinadi')
    expect(wrapper.get('[data-test="summary"]').text()).toContain('1 ta tayyor, 2 ta noaniq')
    expect(wrapper.get('[data-test="call"]').attributes('href')).toBe('tel:+998901234567')
    expect(wrapper.get('[data-test="confirm-note"]').text()).toBe('Mijoz Telegramda «Tasdiqlash»ni bosmaguncha buyurtma berilmaydi.')
    expect(wrapper.get('[data-test="send"]').attributes('disabled')).toBeDefined()
  })

  it('an app request says the customer confirms in the app and the reply appears there', async () => {
    const appDetail = detail({ channel: 'app', reason: 'chat_message' })
    stubApi(standard({ queue: queue([item()]) }, (url) => (url.endsWith('/requests/r1/claim') ? json(appDetail) : undefined)))
    const wrapper = await mountPage()
    await openR1(wrapper)
    expect(wrapper.get('[data-test="confirm-note"]').text()).toBe('Mijoz ilovada savatni tasdiqlamaguncha buyurtma berilmaydi.')
    expect(wrapper.get('[data-test="reply-app-hint"]').text()).toBe('Javobingiz mijozga ilovada koʻrinadi.')
  })

  it('edits lines: candidate pick, qty step, remove, add from search; saves once debounced with the full list', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })
    stubApi(standard({ queue: queue([item()]) }))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="line-2"] [data-test="candidate-p-w2"]').trigger('click')
    expect(wrapper.get('[data-test="line-2"] [data-test="line-state"]').text()).toBe('Aniq')
    await wrapper.get('[data-test="line-1"] [data-test="qty-up"]').trigger('click')
    expect(wrapper.get('[data-test="line-1"] [data-test="qty"]').text()).toBe('2,5 kg')
    await wrapper.get('[data-test="line-1"] [data-test="qty-down"]').trigger('click')
    await wrapper.get('[data-test="line-1"] [data-test="qty-down"]').trigger('click')
    expect(wrapper.get('[data-test="line-1"] [data-test="qty"]').text()).toBe('1,5 kg')
    await wrapper.get('[data-test="line-3"]').trigger('click')
    await wrapper.get('[data-test="search"]').setValue('gosht')
    vi.advanceTimersByTime(250)
    await flushPromises()
    expect(wrapper.get('[data-test="result-p-beef"]').text()).toContain('Mol goʻshti, lahm · 95 000 · bor')
    await wrapper.get('[data-test="choose-p-beef"]').trigger('click')
    expect(wrapper.get('[data-test="line-3"] [data-test="line-state"]').text()).toBe('Aniq')
    expect(wrapper.get('[data-test="summary"]').text()).toContain('3 ta tayyor, 0 ta noaniq')
    expect(calls.filter((call) => call.method === 'PUT')).toHaveLength(0)
    vi.advanceTimersByTime(400)
    await flushPromises()
    const puts = calls.filter((call) => call.method === 'PUT')
    expect(puts).toHaveLength(1)
    expect(puts[0]?.body).toEqual({ lines: [
      { phrase: 'ikki kilo kartoshka', product_id: 'p-pot', qty: '1.5' },
      { phrase: 'bitta katta gazli suv', product_id: 'p-w2', qty: '1' },
      { phrase: 'goʻshtdan bir kilo', product_id: 'p-beef', qty: '1' }
    ] })
    await wrapper.get('[data-test="line-2"] [data-test="line-remove"]').trigger('click')
    expect(wrapper.find('[data-test="line-2"]').exists()).toBe(false)
    vi.advanceTimersByTime(400)
    await flushPromises()
    expect(calls.filter((call) => call.method === 'PUT').at(-1)?.body).toEqual({ lines: [
      { phrase: 'ikki kilo kartoshka', product_id: 'p-pot', qty: '1.5' },
      { phrase: 'goʻshtdan bir kilo', product_id: 'p-beef', qty: '1' }
    ] })
  })

  it('adds a new line from search when no line is selected', async () => {
    stubApi(standard({ queue: queue([item()]) }))
    await mountPage()
    const store = useVoiceStore()
    await store.open('r1')
    store.select(null)
    store.addProduct(beef as never)
    expect(store.lines.at(-1)).toMatchObject({ phrase: null, qty: '0.5', product: { product_id: 'p-beef' } })
  })

  it('opens and sends at once: the send body carries the resolved lines and no separate save is needed', async () => {
    stubApi(standard({ queue: queue([item()]) }))
    const wrapper = await mountPage()
    await openR1(wrapper)
    const store = useVoiceStore()
    await wrapper.get('[data-test="line-2"] [data-test="candidate-p-w1"]').trigger('click')
    await wrapper.get('[data-test="line-3"] [data-test="line-remove"]').trigger('click')
    expect(wrapper.get('[data-test="send"]').attributes('disabled')).toBeUndefined()
    const sending = store.send()
    expect(store.readOnly).toBe(true)
    await sending
    await flushPromises()
    await new Promise((resolve) => setTimeout(resolve, 450))
    await flushPromises()
    const order = calls.filter((call) => call.method !== 'GET').map((call) => `${call.method} ${call.url.split('/').pop() ?? ''}`)
    expect(order).toEqual(['POST claim', 'POST send'])
    expect(calls.find((call) => call.url.endsWith('/send'))?.body).toEqual({ lines: [
      { phrase: 'ikki kilo kartoshka', product_id: 'p-pot', qty: '2' },
      { phrase: 'bitta katta gazli suv', product_id: 'p-w1', qty: '1' }
    ] })
    expect(wrapper.get('[data-test="send-done"]').text()).toBe('Mijozga yuborildi. Tasdiqlashini kutamiz.')
    expect(wrapper.get('[data-test="send"]').attributes('disabled')).toBeDefined()
    expect(store.sendResult?.proposal_id).toBe('vp1')
  })

  it('a rejected send maps lines.N back to the right row through the resolved list', async () => {
    stubApi(standard({ queue: queue([item()]) }, (url) => (url.endsWith('/send') ? json({ code: 'voice.lines_invalid', message: 'x', fields: { 'lines.1': 'qty_step' } }, 422) : undefined)))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="line-1"] [data-test="line-remove"]').trigger('click')
    await wrapper.get('[data-test="line-3"] [data-test="line-remove"]').trigger('click')
    await wrapper.get('[data-test="line-2"] [data-test="candidate-p-w1"]').trigger('click')
    useVoiceStore().select(null)
    useVoiceStore().addProduct(beef as never)
    await wrapper.get('[data-test="send"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="send-error"]').text()).toBe('Yuborib boʻlmadi.')
    expect(wrapper.find('[data-test="line-2"] [data-test="line-error"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="line-4"] [data-test="line-error"]').exists()).toBe(true)
    expect(useVoiceStore().dirty).toBe(true)
  })

  it('a failed save marks the draft dirty so the next change retries the save', async () => {
    let fail = true
    stubApi(standard({ queue: queue([item()]) }, (url, method) => (method === 'PUT' && fail ? json({ code: 'internal', message: 'x', fields: null }, 500) : undefined)))
    const wrapper = await mountPage()
    await openR1(wrapper)
    const store = useVoiceStore()
    await wrapper.get('[data-test="line-2"] [data-test="candidate-p-w1"]').trigger('click')
    await store.flush()
    await flushPromises()
    expect(wrapper.find('[data-test="save-error"]').exists()).toBe(true)
    expect(store.dirty).toBe(true)
    fail = false
    await store.flush()
    await flushPromises()
    expect(calls.filter((call) => call.method === 'PUT')).toHaveLength(2)
    expect(store.saveState).toBe('done')
  })

  it('reopening restores operator lines with their saved product data, including a searched product', async () => {
    const saved = { phrase: 'goʻshtdan bir kilo', product_id: 'p-beef', qty: '1.5', name_uz: 'Mol goʻshti, lahm', name_ru: 'Говядина', unit: 'kg' as const, step: '0.5', is_weighed: true, price: 95000, availability: 'in' as const }
    stubApi(standard({ queue: queue([item()]) }, (url) => (url.endsWith('/claim') ? json(detail({ operator_lines: [saved] })) : undefined)))
    const wrapper = await mountPage()
    await openR1(wrapper)
    expect(wrapper.get('[data-test="line-1"] [data-test="line-product"]').text()).toBe('Mol goʻshti, lahm')
    expect(wrapper.get('[data-test="line-1"] [data-test="qty"]').text()).toBe('1,5 kg')
    expect(wrapper.find('[data-test="line-2"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="summary"]').text()).toContain('1 ta tayyor, 0 ta noaniq')
  })

  it('switching or closing flushes the pending save and releases the claim', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })
    stubApi(standard({ queue: queue([item(), item({ id: 'r2' })]) }, (url) => (url.endsWith('/requests/r2/claim') ? json(detail({ id: 'r2' })) : undefined)))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="line-2"] [data-test="candidate-p-w2"]').trigger('click')
    await wrapper.get('[data-test="queue-r2"]').trigger('click')
    await flushPromises()
    const writes = calls.filter((call) => call.method !== 'GET').map((call) => `${call.method} ${call.url.split('/').slice(-2).join('/')}`)
    expect(writes).toEqual(['POST r1/claim', 'POST r2/claim', 'PUT r1/lines', 'POST r1/release'])
    expect(calls.find((call) => call.method === 'PUT')?.body).toMatchObject({ lines: [{ product_id: 'p-pot' }, { product_id: 'p-w2' }] })
    useVoiceStore().close()
    await flushPromises()
    expect(calls.filter((call) => call.url.endsWith('/r2/release'))).toHaveLength(1)
    vi.advanceTimersByTime(1000)
    await flushPromises()
    expect(calls.filter((call) => call.method === 'PUT')).toHaveLength(1)
  })

  it('keeps polling every 30 s while the tab is hidden and still beeps', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })
    const state = { queue: queue([item()]), version: 'v1' }
    stubApi(standard(state))
    const wrapper = await mountPage()
    window.dispatchEvent(new Event('pointerdown'))
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' })
    document.dispatchEvent(new Event('visibilitychange'))
    const versions = () => calls.filter((call) => call.url.endsWith('/queue/version')).length
    const before = versions()
    vi.advanceTimersByTime(10000)
    await flushPromises()
    expect(versions()).toBe(before)
    state.queue = queue([item(), item({ id: 'r2' })], 'v2')
    state.version = 'v2'
    vi.advanceTimersByTime(20000)
    await flushPromises()
    expect(versions()).toBe(before + 1)
    expect(wrapper.find('[data-test="queue-r2"]').exists()).toBe(true)
    expect(beeps.play).toBe(1)
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' })
  })

  it('the layout badge does not poll while the voice page is open', async () => {
    stubApi(standard({ queue: queue([item()]) }))
    await mountPage(StaffLayout)
    expect(calls.some((call) => call.url.endsWith('/queue/version'))).toBe(false)
  })

  it('shows unclear and new customer together, uz names in en, and offers the unclear dismiss reason', async () => {
    stubApi(standard({ queue: queue([item({ new_customer: true, unknown_count: 2 })]) }))
    const wrapper = await mountPage()
    expect(wrapper.get('[data-test="queue-sub"]').text()).toBe('Ovozli xabar · 0:12 · 2 ta noaniq · yangi mijoz')
    await openR1(wrapper)
    await wrapper.get('[data-test="dismiss"]').trigger('click')
    expect(wrapper.find('[data-test="dismiss-unclear"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="audio-rate"]').attributes('aria-label')).toBe('Tezlik 1×')
    expect(wrapper.get('[data-test="audio-seek"]').attributes('aria-valuetext')).toBe('0:00 / 0:12')
    await wrapper.get('[data-test="audio-player"] audio').trigger('error')
    expect(wrapper.find('[data-test="audio-player"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="no-audio"]').text()).toBe(messages.uz.voiceConsole.noAudio)
    await wrapper.get('[data-test="select-1"]').trigger('click')
    expect(wrapper.get('[data-test="select-1"]').attributes('aria-checked')).toBe('true')
  })

  it('a failed send shows the error and keeps the lines editable', async () => {
    stubApi(standard({ queue: queue([item()]) }, (url) => (url.endsWith('/send') ? json({ code: 'proposal.empty', message: 'x', fields: null }, 409) : undefined)))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="line-2"] [data-test="candidate-p-w1"]').trigger('click')
    await wrapper.get('[data-test="line-3"] [data-test="line-remove"]').trigger('click')
    await wrapper.get('[data-test="send"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="send-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="send-done"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="send"]').attributes('disabled')).toBeUndefined()
  })

  it('shows who holds the claim, keeps the request read-only and takes it over on request', async () => {
    let taken = false
    stubApi(standard({ queue: queue([item()]) }, (url, method, body) => {
      if (url.endsWith('/claim') && !(body as { takeover: boolean }).takeover) return json({ code: 'voice.claimed', message: 'x', fields: { claimed_by: 'Sam' } }, 409)
      if (url.endsWith('/claim')) { taken = true; return json(detail()) }
      if (url.endsWith('/requests/r1') && method === 'GET') return json(detail({ claimed_by: 'Sam', claimed_by_me: false }))
      return undefined
    }))
    const wrapper = await mountPage()
    await openR1(wrapper)
    expect(wrapper.get('[data-test="claimed-warning"]').text()).toContain('Bu soʻrovni Sam ochgan.')
    expect(wrapper.get('[data-test="line-2"] [data-test="candidate-p-w1"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="takeover"]').trigger('click')
    await flushPromises()
    expect(taken).toBe(true)
    expect(wrapper.find('[data-test="claimed-warning"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="line-2"] [data-test="candidate-p-w1"]').attributes('disabled')).toBeUndefined()
  })

  it('dismisses with a reason', async () => {
    stubApi(standard({ queue: queue([item()]) }, (url) => (url.endsWith('/dismiss') ? json(detail({ status: 'discarded' })) : undefined)))
    const wrapper = await mountPage()
    await openR1(wrapper)
    await wrapper.get('[data-test="dismiss"]').trigger('click')
    await wrapper.get('[data-test="dismiss-spam"]').trigger('click')
    await flushPromises()
    expect(calls.find((call) => call.url.endsWith('/dismiss'))?.body).toEqual({ reason: 'spam' })
    expect(wrapper.get('[data-test="dismiss-done"]').text()).toBe('Soʻrov yopildi.')
  })

  it('forgets everything of user A when the session resets', async () => {
    stubApi(standard({ queue: queue([item()]) }))
    await mountPage()
    const store = useVoiceStore()
    await store.open('r1')
    store.resetForSession()
    expect(store.queue).toBeNull()
    expect(store.lines).toEqual([])
    expect(store.openId).toBeNull()
    expect(store.count).toBe(0)
  })
})
