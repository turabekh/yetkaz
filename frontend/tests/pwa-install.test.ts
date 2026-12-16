// @vitest-environment happy-dom
import { readFileSync, existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import InstallBanner from '../src/ui/customer/InstallBanner.vue'
import { messages } from '../src/core/i18n'
import { androidShellUserAgentMarker } from '../src/core/androidShell'
import { installDismissedKey, installOffer, isIos, useInstallStore, type InstallEnvironment, type InstallPromptEvent } from '../src/core/stores/install'
import type { KeyValueStorage } from '../src/core/storage'
import { bypassServerRoutes } from '../src-pwa/serviceWorkerBypass'
import { isUpdateReady, markUpdateReady, resetUpdateState, takeOverNavigation, updateCheckMs, watchForTakeover, watchForUpdates } from '../src/core/pwa/appUpdate'

const androidChrome = 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36'
const iphoneSafari = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'
const macSafari = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Version/18.0 Safari/605.1.15'

function environment(overrides: Partial<InstallEnvironment> = {}): InstallEnvironment {
  return { userAgent: androidChrome, maxTouchPoints: 5, standalone: false, inTelegram: false, ...overrides }
}

function memoryStorage(): KeyValueStorage & { data: Map<string, string> } {
  const data = new Map<string, string>()
  return { data, read: (key) => data.get(key) ?? null, write: (key, value) => void data.set(key, value) }
}

function promptEvent(outcome: 'accepted' | 'dismissed'): Event & InstallPromptEvent {
  const event = new Event('beforeinstallprompt', { cancelable: true }) as Event & InstallPromptEvent
  event.prompt = vi.fn(async () => undefined)
  event.userChoice = Promise.resolve({ outcome })
  return event
}

describe('install offer', () => {
  const base = { canPrompt: false, installed: false, dismissed: false }

  it('offers the browser prompt when the browser has one', () => {
    expect(installOffer({ ...base, environment: environment(), canPrompt: true })).toBe('prompt')
  })

  it('offers nothing on a browser without a prompt that is not iOS', () => {
    expect(installOffer({ ...base, environment: environment() })).toBe('none')
    expect(installOffer({ ...base, environment: environment({ userAgent: macSafari, maxTouchPoints: 0 }) })).toBe('none')
  })

  it('offers the home screen hint on iPhone and on iPad that reports as a Mac', () => {
    expect(installOffer({ ...base, environment: environment({ userAgent: iphoneSafari }) })).toBe('ios')
    expect(installOffer({ ...base, environment: environment({ userAgent: macSafari, maxTouchPoints: 5 }) })).toBe('ios')
    expect(isIos(macSafari, 0)).toBe(false)
  })

  it.each([
    ['already installed', { installed: true }, {}],
    ['dismissed', { dismissed: true }, {}],
    ['running as an installed app', {}, { standalone: true }],
    ['inside Telegram', {}, { inTelegram: true }],
    ['inside the Android app', {}, { userAgent: `${androidChrome} ${androidShellUserAgentMarker}` }]
  ])('offers nothing when %s', (_name, flags, env) => {
    expect(installOffer({ ...base, canPrompt: true, ...flags, environment: environment(env) })).toBe('none')
    expect(installOffer({ ...base, ...flags, environment: environment({ userAgent: iphoneSafari, ...env }) })).toBe('none')
  })
})

describe('install store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('keeps the browser prompt for later and stops the browser showing its own', () => {
    const store = useInstallStore()
    const target = new EventTarget()
    store.listen(target, memoryStorage())
    expect(store.canPrompt).toBe(false)
    const event = promptEvent('accepted')
    target.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(true)
    expect(store.canPrompt).toBe(true)
    expect(store.offer(environment())).toBe('prompt')
  })

  it('shows the prompt once and marks the app installed when accepted', async () => {
    const store = useInstallStore()
    const target = new EventTarget()
    store.listen(target, memoryStorage())
    const event = promptEvent('accepted')
    target.dispatchEvent(event)
    await store.install()
    await store.install()
    expect(event.prompt).toHaveBeenCalledTimes(1)
    expect(store.installed).toBe(true)
    expect(store.offer(environment())).toBe('none')
  })

  it('drops the used prompt when the customer declines', async () => {
    const store = useInstallStore()
    const target = new EventTarget()
    store.listen(target, memoryStorage())
    target.dispatchEvent(promptEvent('dismissed'))
    await store.install()
    expect(store.installed).toBe(false)
    expect(store.canPrompt).toBe(false)
    expect(store.pending).toBe(false)
  })

  it('survives a prompt that throws', async () => {
    const store = useInstallStore()
    const target = new EventTarget()
    store.listen(target, memoryStorage())
    const event = promptEvent('accepted')
    event.prompt = vi.fn(async () => {
      throw new Error('not allowed')
    })
    target.dispatchEvent(event)
    await expect(store.install()).resolves.toBeUndefined()
    expect(store.pending).toBe(false)
    expect(store.installed).toBe(false)
  })

  it('hides the offer after the browser reports the install', () => {
    const store = useInstallStore()
    const target = new EventTarget()
    store.listen(target, memoryStorage())
    target.dispatchEvent(promptEvent('accepted'))
    target.dispatchEvent(new Event('appinstalled'))
    expect(store.offer(environment())).toBe('none')
  })

  it('remembers a dismissal across a fresh store', () => {
    const storage = memoryStorage()
    const first = useInstallStore()
    first.listen(new EventTarget(), storage)
    first.dismiss(storage)
    expect(storage.data.get(installDismissedKey)).toBe('1')

    setActivePinia(createPinia())
    const second = useInstallStore()
    const target = new EventTarget()
    second.listen(target, storage)
    target.dispatchEvent(promptEvent('accepted'))
    expect(second.offer(environment())).toBe('none')
  })
})

describe('install banner', () => {
  function mountBanner(locale: 'uz' | 'ru', userAgent: string) {
    const pinia = createPinia()
    setActivePinia(pinia)
    vi.stubGlobal('navigator', { userAgent, maxTouchPoints: 5 })
    localStorage.clear()
    const store = useInstallStore()
    const target = new EventTarget()
    store.listen(target)
    const wrapper = mount(InstallBanner, {
      global: { plugins: [pinia, createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]], stubs: { 'q-icon': true, 'q-spinner': true } }
    })
    return { wrapper, store, target }
  }

  it('is absent when the browser offers no install', () => {
    const { wrapper } = mountBanner('uz', androidChrome)
    expect(wrapper.find('[data-test="install-banner"]').exists()).toBe(false)
    vi.unstubAllGlobals()
  })

  it('shows an Uzbek install button that opens the browser prompt, then disappears', async () => {
    const { wrapper, target } = mountBanner('uz', androidChrome)
    const event = promptEvent('accepted')
    target.dispatchEvent(event)
    await flushPromises()
    expect(wrapper.get('[data-test="install-banner"]').attributes('data-offer')).toBe('prompt')
    expect(wrapper.get('[data-test="install-action"]').text()).toContain(messages.uz.install.action)
    await wrapper.get('[data-test="install-action"]').trigger('click')
    await flushPromises()
    expect(event.prompt).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-test="install-banner"]').exists()).toBe(false)
    vi.unstubAllGlobals()
  })

  it('shows the Russian home screen hint on iPhone with no install button', () => {
    const { wrapper } = mountBanner('ru', iphoneSafari)
    expect(wrapper.get('[data-test="install-banner"]').attributes('data-offer')).toBe('ios')
    expect(wrapper.get('[data-test="install-text"]').text()).toBe(messages.ru.install.iosHint)
    expect(wrapper.find('[data-test="install-action"]').exists()).toBe(false)
    vi.unstubAllGlobals()
  })

  it('closes for good when dismissed', async () => {
    const { wrapper } = mountBanner('uz', iphoneSafari)
    await wrapper.get('[data-test="install-dismiss"]').trigger('click')
    expect(wrapper.find('[data-test="install-banner"]').exists()).toBe(false)
    expect(localStorage.getItem(installDismissedKey)).toBe('1')
    vi.unstubAllGlobals()
  })
})

describe('installable app files', () => {
  const root = resolve(__dirname, '..')
  const manifest = JSON.parse(readFileSync(resolve(root, 'src-pwa/manifest.json'), 'utf8')) as {
    id: string
    start_url: string
    scope: string
    display: string
    display_override: string[]
    name: string
    short_name: string
    icons: { src: string; sizes: string; type: string; purpose: string }[]
  }

  function pngSize(path: string): string {
    const bytes = readFileSync(path)
    expect(bytes.subarray(1, 4).toString('latin1')).toBe('PNG')
    return `${bytes.readUInt32BE(16)}x${bytes.readUInt32BE(20)}`
  }

  it('declares what browsers need to offer an install', () => {
    expect(manifest).toMatchObject({ id: '/', start_url: '/', scope: '/', display: 'standalone', display_override: ['standalone', 'minimal-ui'], name: 'Yetkaz', short_name: 'Yetkaz' })
    const any = manifest.icons.filter((icon) => icon.purpose === 'any').map((icon) => icon.sizes)
    expect(any).toEqual(expect.arrayContaining(['192x192', '512x512']))
    expect(manifest.icons.some((icon) => icon.purpose === 'maskable' && icon.sizes === '512x512')).toBe(true)
  })

  it('ships every manifest icon as a PNG of the declared size', () => {
    for (const icon of manifest.icons) {
      expect(icon.type).toBe('image/png')
      expect(pngSize(resolve(root, 'public', icon.src.slice(1)))).toBe(icon.sizes)
    }
  })

  it('ships the icons the page head links to', () => {
    for (const size of [120, 152, 167, 180]) expect(pngSize(resolve(root, `public/icons/apple-icon-${size}x${size}.png`))).toBe(`${size}x${size}`)
    for (const file of ['icons/favicon-32x32.png', 'icons/safari-pinned-tab.svg', 'favicon.ico']) expect(existsSync(resolve(root, 'public', file))).toBe(true)
    const page = readFileSync(resolve(root, 'index.html'), 'utf8')
    expect(page).toContain('href="/icons/favicon-32x32.png"')
    expect(page).toContain('href="/favicon.ico"')
  })

  it('keeps the service worker away from API and webhook addresses', () => {
    const options: { navigateFallbackDenylist?: RegExp[] } = { navigateFallbackDenylist: [/sw\.js$/] }
    bypassServerRoutes(options)
    const bypassed = (path: string) => (options.navigateFallbackDenylist ?? []).some((pattern) => pattern.test(path))
    expect(options.navigateFallbackDenylist).toHaveLength(4)
    for (const path of ['/api', '/api/reports/sales.csv', '/api/click/prepare', '/telegram/webhook', '/manifest.json', '/sw.js']) expect(bypassed(path)).toBe(true)
    expect(readFileSync(resolve(root, 'quasar.config.ts'), 'utf8')).toContain('extendPWAGenerateSWOptions: bypassServerRoutes')
    for (const path of ['/', '/cart', '/admin/products', '/apiary', '/orders/telegram']) expect(bypassed(path)).toBe(false)
  })
})

describe('automatic app update', () => {
  const root = resolve(__dirname, '..')
  afterEach(() => resetUpdateState())

  it('leaves navigation alone until a new version is ready, then loads the next page from the server once', () => {
    const assign = vi.fn()
    expect(takeOverNavigation('/cart', { assign })).toBe(false)
    expect(assign).not.toHaveBeenCalled()
    markUpdateReady()
    expect(isUpdateReady()).toBe(true)
    expect(takeOverNavigation('/cart', { assign })).toBe(true)
    expect(assign).toHaveBeenCalledWith('/cart')
    expect(takeOverNavigation('/orders', { assign })).toBe(false)
    expect(assign).toHaveBeenCalledTimes(1)
  })

  it('checks for a new version on a timer and when the app comes back to the foreground, only while visible', () => {
    const update = vi.fn(async () => undefined)
    const listeners: (() => void)[] = []
    const doc = { visibilityState: 'visible', addEventListener: (_type: 'visibilitychange', listener: () => void) => { listeners.push(listener) }, removeEventListener: vi.fn() }
    let tick: () => void = () => undefined
    const timers = { setInterval: (handler: () => void, ms: number) => { tick = handler; return ms }, clearInterval: vi.fn() }
    const stop = watchForUpdates({ update }, doc, timers)
    tick()
    expect(update).toHaveBeenCalledTimes(1)
    doc.visibilityState = 'hidden'
    tick()
    listeners[0]?.()
    expect(update).toHaveBeenCalledTimes(1)
    doc.visibilityState = 'visible'
    listeners[0]?.()
    expect(update).toHaveBeenCalledTimes(2)
    stop()
    expect(timers.clearInterval).toHaveBeenCalledWith(updateCheckMs)
    expect(doc.removeEventListener).toHaveBeenCalled()
  })

  function takeoverRig(controller: unknown, visibility: string) {
    const changes: (() => void)[] = []
    const shown: (() => void)[] = []
    const workers = { controller, addEventListener: (_type: 'controllerchange', listener: () => void) => { changes.push(listener) } }
    const doc = { visibilityState: visibility, addEventListener: (_type: 'visibilitychange', listener: () => void) => { shown.push(listener) }, removeEventListener: vi.fn() }
    const location = { reload: vi.fn() }
    const clock = { time: 0, now() { return this.time } }
    watchForTakeover(workers, doc, location, clock, 15000)
    return { change: () => changes[0]?.(), visibility: () => shown[0]?.(), doc, location, clock }
  }

  it('reloads at once when a new version takes over right after the app starts', () => {
    const rig = takeoverRig({}, 'visible')
    rig.clock.time = 4000
    rig.change()
    expect(rig.location.reload).toHaveBeenCalledTimes(1)
    expect(isUpdateReady()).toBe(false)
  })

  it('waits while the app is in use, then reloads when it goes to the background', () => {
    const rig = takeoverRig({}, 'visible')
    rig.clock.time = 60000
    rig.change()
    expect(rig.location.reload).not.toHaveBeenCalled()
    expect(isUpdateReady()).toBe(true)
    rig.doc.visibilityState = 'hidden'
    rig.visibility()
    expect(rig.location.reload).toHaveBeenCalledTimes(1)
    rig.doc.visibilityState = 'visible'
    rig.visibility()
    expect(rig.location.reload).toHaveBeenCalledTimes(1)
  })

  it('reloads a backgrounded app as soon as the new version takes over', () => {
    const rig = takeoverRig({}, 'hidden')
    rig.clock.time = 600000
    rig.change()
    expect(rig.location.reload).toHaveBeenCalledTimes(1)
  })

  it('does not reload on the first install, only on a later takeover', () => {
    const rig = takeoverRig(null, 'visible')
    rig.change()
    expect(rig.location.reload).not.toHaveBeenCalled()
    expect(isUpdateReady()).toBe(false)
    rig.change()
    expect(rig.location.reload).toHaveBeenCalledTimes(1)
  })

  it('registers the worker with the update hooks and guards navigation in the boot file', () => {
    expect(readFileSync(resolve(root, 'src-pwa/register-sw.ts'), 'utf8')).toContain('watchForTakeover(navigator.serviceWorker, document, window.location, Date)')
    const registration = readFileSync(resolve(root, 'src-pwa/register-sw.ts'), 'utf8')
    expect(registration).toContain('updated: () => markUpdateReady()')
    expect(registration).toContain('watchForUpdates(registration, document, window)')
    expect(registration).toContain("'vite:preloadError'")
    expect(readFileSync(resolve(root, 'src/boot/app.ts'), 'utf8')).toContain('takeOverNavigation(router.resolve(to).href, window.location)')
  })
})
