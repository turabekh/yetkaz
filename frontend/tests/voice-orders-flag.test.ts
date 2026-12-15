// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import HomePage from '../src/ui/customer/HomePage.vue'
import HomeVoice from '../src/ui/customer/voice/HomeVoice.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import { flagKeys } from '../src/core/flags/keys'
import { useFlagsStore } from '../src/core/stores/flags'
import { useSessionStore } from '../src/core/stores/session'
import { setVoiceOrderDeps, useVoiceOrderStore } from '../src/core/stores/voiceOrder'
import type { ApiClient } from '../src/core/api/client'
import type { AppVoiceApi, AppVoiceRequest } from '../src/core/api/appVoice'
import type { RecorderEnv } from '../src/core/voice/recorder'
import type { Me } from '../src/core/api/types'

const blank = { template: '<div />' }
const customer = { id: 'u1', username: null, full_name: 'Ali', phone: '+998901234567', roles: ['customer'], locale: 'uz' } as unknown as Me

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function waiting(): AppVoiceRequest {
  return { id: 'r1', status: 'received', reason: null, proposal: null } as unknown as AppVoiceRequest
}

let client: { current: ReturnType<typeof vi.fn>; show: ReturnType<typeof vi.fn>; upload: ReturnType<typeof vi.fn> }
let getUserMedia: ReturnType<typeof vi.fn>
let timers: Array<() => void>

beforeEach(() => {
  setActivePinia(createPinia())
  timers = []
  client = { current: vi.fn(async () => waiting()), show: vi.fn(async () => waiting()), upload: vi.fn(async () => ({ id: 'r1' })) }
  getUserMedia = vi.fn(async () => {
    throw new Error('no microphone in tests')
  })
  setVoiceOrderDeps({
    client: client as unknown as AppVoiceApi,
    env: { getUserMedia } as unknown as RecorderEnv,
    setTimer: (fn) => timers.push(fn),
    clearTimer: () => undefined
  })
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/catalog/home') return json({ store: { name: 'Ali market' }, categories: [] })
    return json({ items: [] })
  }))
})
afterEach(() => vi.unstubAllGlobals())

async function mountHome(signedIn: boolean, prepare: () => void = () => undefined) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  if (signedIn) session.$patch({ status: 'signed_in', me: customer })
  else session.$patch({ status: 'signed_out', me: null })
  prepare()
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: HomePage },
      { path: '/account/sign-in', name: 'customer-sign-in', component: blank },
      { path: '/account/register', name: 'customer-register', component: blank },
      { path: '/:rest(.*)*', component: blank }
    ]
  })
  await router.push('/')
  const wrapper = mount({ template: '<router-view />' }, {
    global: {
      plugins: [pinia, createI18n({ legacy: false, locale: 'uz', fallbackLocale, messages }), [Quasar, {}], router],
      stubs: { 'q-icon': true, 'q-spinner': true, BuyAgainRow: true }
    },
    attachTo: document.body
  })
  await flushPromises()
  return wrapper
}

function expectNoVoice(wrapper: Awaited<ReturnType<typeof mountHome>>) {
  expect(wrapper.findComponent(HomeVoice).exists()).toBe(false)
  expect(wrapper.find('[data-test="mic-block"]').exists()).toBe(false)
  expect(wrapper.find('.mic').exists()).toBe(false)
  expect(wrapper.text()).not.toContain(messages.uz.catalog.micTitle)
  expect(wrapper.text()).not.toContain(messages.uz.catalog.micHint)
  expect(wrapper.text()).not.toContain(messages.uz.voiceOrder.signIn)
}

describe('voice.orders flag', () => {
  it('is a known public flag key', () => {
    expect(flagKeys).toContain('voice.orders')
  })

  it('is off before the flags load, after a failed load and when the server leaves it out', async () => {
    const flags = useFlagsStore()
    expect(flags.on('voice.orders')).toBe(false)
    await flags.load({ publicFlags: async () => { throw new Error('down') } } as unknown as ApiClient)
    expect(flags.state).toBe('error')
    expect(flags.on('voice.orders')).toBe(false)
    await flags.load({ publicFlags: async () => ({ flags: { 'orders.enabled': true } }) } as unknown as ApiClient)
    expect(flags.on('voice.orders')).toBe(false)
    await flags.load({ publicFlags: async () => ({ flags: { 'voice.orders': true } }) } as unknown as ApiClient)
    expect(flags.on('voice.orders')).toBe(true)
  })
})

describe('home page without voice ordering', () => {
  it('renders no voice block, no microphone and no voice text for a signed-in customer', async () => {
    const wrapper = await mountHome(true)
    expectNoVoice(wrapper)
    expect(wrapper.find('[data-test="search-form"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="categories"]').exists()).toBe(true)
    expect(client.current).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('leaves no empty block between search and the next section', async () => {
    const wrapper = await mountHome(true)
    const page = wrapper.get('.home').element
    const blocks = Array.from(page.children).map((el) => el.getAttribute('data-test') ?? el.tagName.toLowerCase())
    expect(blocks).toEqual(['header', 'search-form', 'buy-again-row-stub', 'categories', 'staff-sign-in-link'])
    wrapper.unmount()
  })

  it('does not promise voice ordering to a signed-out visitor', async () => {
    const wrapper = await mountHome(false)
    expectNoVoice(wrapper)
    const join = wrapper.get('[data-test="home-join"]')
    expect(join.text()).toContain(messages.uz.catalog.joinHintNoVoice)
    expect(join.text()).not.toContain(messages.uz.catalog.joinHint)
    wrapper.unmount()
  })

  it('does not open the proposal sheet for a request left in the store', async () => {
    const wrapper = await mountHome(true, () => {
      useVoiceOrderStore().$patch({ owner: 'u1', requestId: 'r1', phase: 'processing' })
    })
    expect(useVoiceOrderStore().sheetOpen).toBe(false)
    expect(document.body.querySelector('.vsheet')).toBeNull()
    expect(client.show).not.toHaveBeenCalled()
    expect(timers).toEqual([])
    wrapper.unmount()
  })
})

describe('home page with voice ordering', () => {
  it('shows the voice block with the microphone and resumes the waiting request', async () => {
    const wrapper = await mountHome(true, () => useFlagsStore().apply('voice.orders', true))
    expect(wrapper.findComponent(HomeVoice).exists()).toBe(true)
    const block = wrapper.get('[data-test="mic-block"]')
    expect(block.find('button').exists()).toBe(true)
    expect(block.text()).toContain(messages.uz.catalog.micTitle)
    expect(block.text()).toContain(messages.uz.catalog.micHint)
    expect(client.current).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('keeps the voice line in the sign-in card for a visitor', async () => {
    const wrapper = await mountHome(false, () => useFlagsStore().apply('voice.orders', true))
    expect(wrapper.get('[data-test="home-join"]').text()).toContain(messages.uz.catalog.joinHint)
    expect(wrapper.get('[data-test="mic-block"]').text()).toContain(messages.uz.voiceOrder.signIn)
    wrapper.unmount()
  })

  it('appears and disappears when the flag changes, without a reload', async () => {
    const wrapper = await mountHome(true)
    expectNoVoice(wrapper)
    useFlagsStore().apply('voice.orders', true)
    await flushPromises()
    expect(wrapper.findComponent(HomeVoice).exists()).toBe(true)
    expect(client.current).toHaveBeenCalledTimes(1)
    expect(useVoiceOrderStore().requestId).toBe('r1')
    useFlagsStore().apply('voice.orders', false)
    await flushPromises()
    expectNoVoice(wrapper)
    expect(useVoiceOrderStore().sheetOpen).toBe(false)
    const scheduled = timers.length
    const calls = client.show.mock.calls.length
    timers.forEach((fn) => fn())
    await flushPromises()
    expect(client.show.mock.calls.length).toBe(calls)
    expect(timers.length).toBe(scheduled)
    wrapper.unmount()
  })
})

describe('voice order store with the flag off', () => {
  it('does not ask the server for a saved request', async () => {
    const voice = useVoiceOrderStore()
    voice.syncOwner('u1')
    await voice.attach()
    expect(client.current).not.toHaveBeenCalled()
    expect(voice.requestId).toBeNull()
    expect(voice.phase).toBe('idle')
  })

  it('does not resume polling a request it already holds', async () => {
    const voice = useVoiceOrderStore()
    voice.$patch({ owner: 'u1', requestId: 'r1', phase: 'processing' })
    await voice.attach()
    voice.schedulePoll(0)
    await voice.poll(voice.pollSeq)
    expect(timers).toEqual([])
    expect(client.show).not.toHaveBeenCalled()
    expect(voice.sheetOpen).toBe(false)
  })

  it('does not start recording', async () => {
    const voice = useVoiceOrderStore()
    await voice.startRecording()
    expect(getUserMedia).not.toHaveBeenCalled()
    expect(voice.phase).toBe('idle')
  })

  it('resumes and polls once the flag is on', async () => {
    useFlagsStore().apply('voice.orders', true)
    const voice = useVoiceOrderStore()
    voice.syncOwner('u1')
    await voice.attach()
    expect(client.current).toHaveBeenCalledTimes(1)
    expect(voice.requestId).toBe('r1')
    expect(timers.length).toBe(1)
    timers.forEach((fn) => fn())
    await flushPromises()
    expect(client.show).toHaveBeenCalledTimes(1)
  })
})
