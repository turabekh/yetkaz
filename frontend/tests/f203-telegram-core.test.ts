// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as telegram from '../src/core/telegram'
import { countdownParts, secondsLeft } from '../src/core/domain/countdown'
import { fakeWebApp } from './telegramFake'

afterEach(() => vi.unstubAllGlobals())

describe('telegram bridge outside Telegram', () => {
  it('is a safe no-op without window.Telegram', () => {
    expect(telegram.isInTelegram()).toBe(false)
    expect(telegram.initData()).toBeNull()
    expect(telegram.theme()).toBeNull()
    expect(telegram.safeAreaInsets()).toBeNull()
    expect(() => {
      telegram.ready()
      telegram.expand()
      telegram.backButton.show()
      telegram.backButton.hide()
      telegram.backButton.onClick(() => undefined)
      telegram.backButton.offClick(() => undefined)
      telegram.onEvent('themeChanged', () => undefined)
      telegram.offEvent('themeChanged', () => undefined)
    }).not.toThrow()
    const callback = vi.fn()
    telegram.onThemeChange(callback)()
    telegram.onSafeAreaChange(callback)()
    expect(callback).not.toHaveBeenCalled()
  })

  it('treats the script loaded in a normal browser (empty initData) as outside Telegram', () => {
    const app = fakeWebApp({ initData: '' })
    telegram.ready()
    telegram.backButton.show()
    expect(telegram.isInTelegram()).toBe(false)
    expect(app.ready).not.toHaveBeenCalled()
    expect(app.BackButton.show).not.toHaveBeenCalled()
  })

  it('does not load the Telegram script without launch parameters', async () => {
    const loaded = await telegram.loadTelegramScript(document, { hash: '', search: '' })
    expect(loaded).toBe(false)
    expect(document.querySelector(`script[src="${telegram.telegramScriptUrl}"]`)).toBeNull()
  })

  it('injects the Telegram script only when launched from Telegram', async () => {
    const script = { src: '', onload: null as (() => void) | null, onerror: null as (() => void) | null }
    const appendChild = vi.fn()
    const doc = { createElement: () => script, head: { appendChild } } as unknown as Document
    const pending = telegram.loadTelegramScript(doc, { hash: '#tgWebAppData=x&tgWebAppVersion=7', search: '' })
    expect(appendChild).toHaveBeenCalledWith(script)
    expect(script.src).toBe(telegram.telegramScriptUrl)
    fakeWebApp()
    script.onload?.()
    expect(await pending).toBe(true)
  })
})

describe('telegram bridge inside Telegram', () => {
  it('exposes init data and forwards ready, expand and the back button', () => {
    const app = fakeWebApp()
    const handler = () => undefined
    expect(telegram.isInTelegram()).toBe(true)
    expect(telegram.initData()).toBe('query_id=1&hash=abc')
    telegram.ready()
    telegram.expand()
    telegram.backButton.show()
    telegram.backButton.hide()
    telegram.backButton.onClick(handler)
    telegram.backButton.offClick(handler)
    telegram.onEvent('viewportChanged', handler)
    telegram.offEvent('viewportChanged', handler)
    expect(app.ready).toHaveBeenCalledOnce()
    expect(app.expand).toHaveBeenCalledOnce()
    expect(app.BackButton.show).toHaveBeenCalledOnce()
    expect(app.BackButton.hide).toHaveBeenCalledOnce()
    expect(app.BackButton.onClick).toHaveBeenCalledWith(handler)
    expect(app.BackButton.offClick).toHaveBeenCalledWith(handler)
    expect(app.onEvent).toHaveBeenCalledWith('viewportChanged', handler)
    expect(app.offEvent).toHaveBeenCalledWith('viewportChanged', handler)
  })

  it('reports the theme now and on themeChanged, and stops after unsubscribe', () => {
    const app = fakeWebApp()
    const seen: string[] = []
    const stop = telegram.onThemeChange((value) => seen.push(value.colorScheme))
    app.colorScheme = 'light'
    app.emit('themeChanged')
    stop()
    app.emit('themeChanged')
    expect(seen).toEqual(['dark', 'light'])
    expect(app.listeners('themeChanged')).toBe(0)
    expect(telegram.themeCssVars({ colorScheme: 'dark', params: { bg_color: '#101010' } })).toEqual({ '--tg-bg-color': '#101010' })
  })

  it('sums device and content safe-area insets and follows changes', () => {
    const app = fakeWebApp()
    const seen: number[] = []
    const stop = telegram.onSafeAreaChange((value) => seen.push(value.top))
    app.contentSafeAreaInset = { top: 0, bottom: 0, left: 0, right: 0 }
    app.emit('contentSafeAreaChanged')
    stop()
    expect(seen).toEqual([60, 20])
    expect(app.listeners('safeAreaChanged')).toBe(0)
    expect(telegram.insetCssVars({ top: 60, bottom: 10, left: 0, right: 0 })['--tg-inset-top']).toBe('60px')
  })
})

describe('countdown', () => {
  it.each([
    ['2026-11-19T10:10:00Z', '2026-11-19T10:00:00Z', 600, { minutes: '10', seconds: '00' }],
    ['2026-11-19T10:00:05Z', '2026-11-19T10:00:00Z', 5, { minutes: '0', seconds: '05' }],
    ['2026-11-19T10:00:00Z', '2026-11-19T10:01:00Z', 0, { minutes: '0', seconds: '00' }],
    ['not a date', '2026-11-19T10:00:00Z', 0, { minutes: '0', seconds: '00' }]
  ])('expires %s at now %s', (expires, now, seconds, parts) => {
    expect(secondsLeft(expires, Date.parse(now))).toBe(seconds)
    expect(countdownParts(seconds)).toEqual(parts)
  })
})
