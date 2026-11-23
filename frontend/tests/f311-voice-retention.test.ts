// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import VoicePage from '../src/ui/staff/voice/VoicePage.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'
import type { VoiceQueue, VoiceRequestDetail } from '../src/core/api/voice'
import type { Me } from '../src/core/api/types'

const NOW = '2026-11-20T06:00:00Z'
const mounted: { unmount: () => void }[] = []

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

const queue: VoiceQueue = {
  items: [{ id: 'r1', customer: { first_name: 'Zara', phone: '+998901234567' }, new_customer: false, kind: 'voice', duration_seconds: 12, reason: 'unknown', unknown_count: 0, line_count: 0, created_at: '2026-11-20T05:57:00Z', claimed_by: null }],
  count: 1, version: 'v1', server_now: NOW, config: { sound: false, attention_minutes: 2, claim_minutes: 10 }
} as VoiceQueue

function detail(overrides: Partial<VoiceRequestDetail>): VoiceRequestDetail {
  return {
    id: 'r1', status: 'needs_operator', kind: 'voice', channel: 'telegram', duration_seconds: 12, created_at: '2026-11-20T05:57:00Z',
    transcript: 'ikki kilo kartoshka', language: 'uz', transcript_confidence: null, reason: 'unknown', lines: [], fixes: [],
    operator_lines: null, audio_url: null, customer: { first_name: 'Zara', phone: '+998901234567' }, new_customer: false,
    claimed_by: 'ali', claimed_by_me: true, claimed_at: NOW, server_now: NOW, ...overrides
  } as VoiceRequestDetail
}

async function openWith(body: VoiceRequestDetail) {
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    if (url.endsWith('/staff/voice/queue/version')) return json({ version: 'v1', count: 1 })
    if (url.endsWith('/staff/voice/queue')) return json(queue)
    if (url.endsWith('/requests/r1/claim')) return json(body)
    return json(body)
  }))
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  session.status = 'signed_in'
  session.me = { id: 'u1', username: 'ali', roles: ['operator'], locale: 'uz', impersonator: null } as unknown as Me
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }] })
  await router.push('/staff/voice')
  const wrapper = mount(VoicePage, {
    attachTo: document.body,
    global: { plugins: [pinia, router, createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } } }
  })
  mounted.push(wrapper)
  await flushPromises()
  await wrapper.get('[data-test="queue-r1"]').trigger('click')
  await flushPromises()
  return wrapper
}

afterEach(() => {
  for (const wrapper of mounted.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('voice retention in the operator console', () => {
  it('says the audio was deleted after the retention period instead of the generic no-audio text', async () => {
    const wrapper = await openWith(detail({ audio_deleted_at: '2026-11-19T22:00:00Z' }))
    expect(wrapper.get('[data-test="audio-deleted"]').text()).toBe('Audio oʻchirilgan (saqlash muddati tugagan)')
    expect(wrapper.find('[data-test="no-audio"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="audio-player"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="transcript"]').text()).toContain('ikki kilo kartoshka')
  })

  it('keeps the generic no-audio text when the audio was never stored', async () => {
    const wrapper = await openWith(detail({ audio_deleted_at: null }))
    expect(wrapper.get('[data-test="no-audio"]').text()).toBe(messages.uz.voiceConsole.noAudio)
    expect(wrapper.find('[data-test="audio-deleted"]').exists()).toBe(false)
  })

  it('has the deleted-audio text in ru and en', () => {
    expect(messages.ru.voiceConsole.audioDeleted).toBe('Аудио удалено (срок хранения истёк)')
    expect(messages.en.voiceConsole.audioDeleted).toBe('Audio deleted (retention period ended)')
  })
})
