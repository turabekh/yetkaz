import { vi } from 'vitest'

export function fakeWebApp(overrides: Record<string, unknown> = {}) {
  const handlers = new Map<string, Set<() => void>>()
  const back = { show: vi.fn(), hide: vi.fn(), onClick: vi.fn(), offClick: vi.fn() }
  const app = {
    initData: 'query_id=1&hash=abc',
    colorScheme: 'dark',
    themeParams: { bg_color: '#101010', button_color: '#2481cc' },
    safeAreaInset: { top: 20, bottom: 10, left: 0, right: 0 },
    contentSafeAreaInset: { top: 40, bottom: 0, left: 0, right: 0 },
    ready: vi.fn(),
    expand: vi.fn(),
    BackButton: back,
    onEvent: vi.fn((event: string, handler: () => void) => {
      if (!handlers.has(event)) handlers.set(event, new Set())
      handlers.get(event)?.add(handler)
    }),
    offEvent: vi.fn((event: string, handler: () => void) => handlers.get(event)?.delete(handler)),
    emit(event: string) {
      for (const handler of handlers.get(event) ?? []) handler()
    },
    listeners(event: string) {
      return handlers.get(event)?.size ?? 0
    },
    ...overrides
  }
  vi.stubGlobal('Telegram', { WebApp: app })
  return app
}
