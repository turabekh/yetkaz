// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as telegram from '../src/core/telegram'
import { fakeWebApp } from './telegramFake'

const noParams = { hash: '', search: '' }

function scriptDoc() {
  const script = { src: '', onload: null as (() => void) | null, onerror: null as (() => void) | null }
  const appendChild = vi.fn()
  const doc = { createElement: () => script, head: { appendChild } } as unknown as Document
  return { script, appendChild, doc }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  sessionStorage.clear()
})

describe('Telegram launch detection', () => {
  it('detects launch parameters in the hash or the query', () => {
    expect(telegram.launchedFromTelegram({ hash: '#tgWebAppData=x', search: '' }, {})).toBe(true)
    expect(telegram.launchedFromTelegram({ hash: '', search: '?tgWebAppData=x' }, {})).toBe(true)
    expect(telegram.launchedFromTelegram(noParams, {})).toBe(false)
    expect(telegram.launchedFromTelegram(noParams, null)).toBe(false)
  })

  it('still counts as launched after history navigation and reload through stored init params', () => {
    const host = { sessionStorage: { getItem: (key: string) => (key === '__telegram__initParams' ? '{"tgWebAppData":"x"}' : null) } }
    expect(telegram.launchedFromTelegram(noParams, host)).toBe(true)
    expect(telegram.launchedFromTelegram(noParams, { sessionStorage: { getItem: () => null } })).toBe(false)
  })

  it('reads the real sessionStorage by default', () => {
    expect(telegram.launchedFromTelegram(noParams)).toBe(false)
    sessionStorage.setItem('__telegram__initParams', '{"tgWebAppData":"x"}')
    expect(telegram.launchedFromTelegram(noParams)).toBe(true)
  })

  it('treats a blocked sessionStorage as not launched instead of throwing', () => {
    const host = {
      sessionStorage: {
        getItem: () => {
          throw new Error('blocked')
        }
      }
    }
    expect(telegram.launchedFromTelegram(noParams, host)).toBe(false)
  })

  it('counts the Telegram webview proxy as launched', () => {
    expect(telegram.launchedFromTelegram(noParams, { TelegramWebviewProxy: {} })).toBe(true)
    vi.stubGlobal('TelegramWebviewProxy', { postEvent: () => undefined })
    expect(telegram.launchedFromTelegram(noParams)).toBe(true)
  })

  it('loads the script after a reload when only stored init params remain', async () => {
    sessionStorage.setItem('__telegram__initParams', '{"tgWebAppData":"x"}')
    const { script, appendChild, doc } = scriptDoc()
    const pending = telegram.loadTelegramScript(doc, noParams)
    expect(appendChild).toHaveBeenCalledWith(script)
    fakeWebApp()
    script.onload?.()
    expect(await pending).toBe(true)
  })
})

describe('Telegram script timeout', () => {
  it('resolves false when the script never loads within the timeout', async () => {
    vi.useFakeTimers()
    const { doc } = scriptDoc()
    const resolved = vi.fn()
    void telegram.loadTelegramScript(doc, { hash: '#tgWebAppData=x', search: '' }).then(resolved)
    await vi.advanceTimersByTimeAsync(telegram.telegramScriptTimeoutMs - 1)
    expect(resolved).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(resolved).toHaveBeenCalledWith(false)
  })

  it('keeps the first result when the script loads before the timeout', async () => {
    vi.useFakeTimers()
    const { script, doc } = scriptDoc()
    const pending = telegram.loadTelegramScript(doc, { hash: '#tgWebAppData=x', search: '' })
    fakeWebApp()
    script.onload?.()
    await vi.advanceTimersByTimeAsync(telegram.telegramScriptTimeoutMs)
    expect(await pending).toBe(true)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('resolves false on a load error', async () => {
    const { script, doc } = scriptDoc()
    const pending = telegram.loadTelegramScript(doc, { hash: '#tgWebAppData=x', search: '' })
    script.onerror?.()
    expect(await pending).toBe(false)
  })
})
