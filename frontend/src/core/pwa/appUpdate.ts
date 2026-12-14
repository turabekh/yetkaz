export const updateCheckMs = 5 * 60 * 1000

let ready = false

export function markUpdateReady(): void {
  ready = true
}

export function isUpdateReady(): boolean {
  return ready
}

export function resetUpdateState(): void {
  ready = false
}

export function takeOverNavigation(href: string, location: { assign(url: string): void }): boolean {
  if (!ready) return false
  ready = false
  location.assign(href)
  return true
}

interface UpdatableRegistration {
  update(): Promise<unknown>
}

interface VisibilitySource {
  visibilityState: string
  addEventListener(type: 'visibilitychange', listener: () => void): void
  removeEventListener(type: 'visibilitychange', listener: () => void): void
}

interface Timers {
  setInterval(handler: () => void, ms: number): unknown
  clearInterval(id: never): void
}

export function watchForUpdates(registration: UpdatableRegistration, doc: VisibilitySource, timers: Timers, everyMs: number = updateCheckMs): () => void {
  const check = () => {
    if (doc.visibilityState === 'visible') void registration.update().catch(() => undefined)
  }
  doc.addEventListener('visibilitychange', check)
  const id = timers.setInterval(check, everyMs)
  return () => {
    doc.removeEventListener('visibilitychange', check)
    timers.clearInterval(id as never)
  }
}
