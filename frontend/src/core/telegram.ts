export type ColorScheme = 'light' | 'dark'

export interface Insets {
  top: number
  bottom: number
  left: number
  right: number
}

export interface TelegramTheme {
  colorScheme: ColorScheme
  params: Record<string, string>
}

type Handler = () => void

interface BackButtonApi {
  show: () => void
  hide: () => void
  onClick: (handler: Handler) => void
  offClick: (handler: Handler) => void
}

interface MainButtonApi {
  setText: (text: string) => void
  showProgress?: (leaveActive?: boolean) => void
  hideProgress?: () => void
  show: () => void
  hide: () => void
  enable: () => void
  disable: () => void
  onClick: (handler: Handler) => void
  offClick: (handler: Handler) => void
}

interface WebAppApi {
  initData?: string
  colorScheme?: string
  themeParams?: Record<string, string | undefined>
  safeAreaInset?: Partial<Insets>
  contentSafeAreaInset?: Partial<Insets>
  ready?: () => void
  expand?: () => void
  BackButton?: BackButtonApi
  MainButton?: MainButtonApi
  openLink?: (url: string) => void
  onEvent?: (event: string, handler: Handler) => void
  offEvent?: (event: string, handler: Handler) => void
}

interface TelegramHost {
  Telegram?: { WebApp?: WebAppApi }
}

export const telegramScriptUrl = 'https://telegram.org/js/telegram-web-app.js'

function webApp(): WebAppApi | null {
  if (typeof window === 'undefined') return null
  return (window as unknown as TelegramHost).Telegram?.WebApp ?? null
}

function launched(): WebAppApi | null {
  const app = webApp()
  return app && typeof app.initData === 'string' && app.initData !== '' ? app : null
}

export function isInTelegram(): boolean {
  return launched() !== null
}

export function initData(): string | null {
  return launched()?.initData ?? null
}

export function ready(): void {
  launched()?.ready?.()
}

export function expand(): void {
  launched()?.expand?.()
}

export function onEvent(event: string, handler: Handler): void {
  launched()?.onEvent?.(event, handler)
}

export function offEvent(event: string, handler: Handler): void {
  launched()?.offEvent?.(event, handler)
}

export function theme(): TelegramTheme | null {
  const app = launched()
  if (!app) return null
  const params: Record<string, string> = {}
  for (const [key, value] of Object.entries(app.themeParams ?? {})) if (typeof value === 'string') params[key] = value
  return { colorScheme: app.colorScheme === 'dark' ? 'dark' : 'light', params }
}

function side(value: number | undefined): number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : 0
}

export function safeAreaInsets(): Insets | null {
  const app = launched()
  if (!app) return null
  const outer = app.safeAreaInset ?? {}
  const content = app.contentSafeAreaInset ?? {}
  return {
    top: side(outer.top) + side(content.top),
    bottom: side(outer.bottom) + side(content.bottom),
    left: side(outer.left) + side(content.left),
    right: side(outer.right) + side(content.right)
  }
}

function subscribe<T>(events: readonly string[], read: () => T | null, callback: (value: T) => void): () => void {
  const app = launched()
  const current = read()
  if (!app || current === null) return () => undefined
  callback(current)
  const handler = () => {
    const value = read()
    if (value !== null) callback(value)
  }
  for (const event of events) app.onEvent?.(event, handler)
  return () => {
    for (const event of events) app.offEvent?.(event, handler)
  }
}

export function onThemeChange(callback: (value: TelegramTheme) => void): () => void {
  return subscribe(['themeChanged'], theme, callback)
}

export function onSafeAreaChange(callback: (value: Insets) => void): () => void {
  return subscribe(['safeAreaChanged', 'contentSafeAreaChanged'], safeAreaInsets, callback)
}

export const backButton = {
  show(): void {
    launched()?.BackButton?.show()
  },
  hide(): void {
    launched()?.BackButton?.hide()
  },
  onClick(handler: Handler): void {
    launched()?.BackButton?.onClick(handler)
  },
  offClick(handler: Handler): void {
    launched()?.BackButton?.offClick(handler)
  }
}

export function themeCssVars(value: TelegramTheme): Record<string, string> {
  const vars: Record<string, string> = {}
  for (const [key, colour] of Object.entries(value.params)) vars[`--tg-${key.replace(/_/g, '-')}`] = colour
  return vars
}

export function insetCssVars(value: Insets): Record<string, string> {
  return {
    '--tg-inset-top': `${value.top}px`,
    '--tg-inset-bottom': `${value.bottom}px`,
    '--tg-inset-left': `${value.left}px`,
    '--tg-inset-right': `${value.right}px`
  }
}

export const telegramScriptTimeoutMs = 3000

export interface LaunchContext {
  hash: string
  search: string
}

export interface LaunchHost {
  sessionStorage?: Pick<Storage, 'getItem'>
  TelegramWebviewProxy?: unknown
}

function defaultHost(): LaunchHost | null {
  return typeof window === 'undefined' ? null : (window as unknown as LaunchHost)
}

function storedLaunchParams(host: LaunchHost): boolean {
  try {
    const stored = host.sessionStorage?.getItem('__telegram__initParams')
    return typeof stored === 'string' && stored !== ''
  } catch {
    return false
  }
}

export function launchedFromTelegram(location: LaunchContext, host: LaunchHost | null = defaultHost()): boolean {
  if (location.hash.includes('tgWebAppData') || location.search.includes('tgWebAppData')) return true
  if (!host) return false
  return host.TelegramWebviewProxy !== undefined || storedLaunchParams(host)
}

export function loadTelegramScript(doc: Document, location: LaunchContext, timeoutMs = telegramScriptTimeoutMs): Promise<boolean> {
  if (webApp()) return Promise.resolve(true)
  if (!launchedFromTelegram(location)) return Promise.resolve(false)
  return new Promise((resolve) => {
    let settled = false
    const finish = (value: boolean) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      resolve(value)
    }
    const timer = setTimeout(() => finish(false), timeoutMs)
    const script = doc.createElement('script')
    script.src = telegramScriptUrl
    script.onload = () => finish(webApp() !== null)
    script.onerror = () => finish(false)
    doc.head.appendChild(script)
  })
}

export interface MainButtonState {
  text: string
  enabled: boolean
  progress?: boolean
}

export function hasMainButton(): boolean {
  return launched()?.MainButton !== undefined
}

export interface MainButtonLease {
  release: () => void
  update: (state: MainButtonState) => void
  owns: () => boolean
}

function applyMainButton(button: MainButtonApi, state: MainButtonState) {
  button.setText(state.text)
  if (state.enabled) button.enable()
  else button.disable()
  if (state.progress) button.showProgress?.(false)
  else button.hideProgress?.()
}

let mainButtonHolder: { handler: Handler } | null = null

export function showMainButton(state: MainButtonState, handler: Handler): MainButtonLease {
  const button = launched()?.MainButton
  if (!button) return { release: () => undefined, update: () => undefined, owns: () => false }
  if (mainButtonHolder) button.offClick(mainButtonHolder.handler)
  const holder = { handler }
  mainButtonHolder = holder
  applyMainButton(button, state)
  button.onClick(handler)
  button.show()
  return {
    owns: () => mainButtonHolder === holder,
    update: (next) => {
      if (mainButtonHolder === holder) applyMainButton(button, next)
    },
    release: () => {
      if (mainButtonHolder !== holder) return
      mainButtonHolder = null
      button.offClick(handler)
      button.hide()
    }
  }
}

export function openLink(url: string): boolean {
  const app = launched()
  if (!app?.openLink) return false
  app.openLink(url)
  return true
}
