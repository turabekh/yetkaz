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

export const freshStartMs = 15 * 1000

interface ControllerSource {
  controller: unknown
  addEventListener(type: 'controllerchange', listener: () => void): void
}

interface ReloadTarget {
  reload(): void
}

interface Clock {
  now(): number
}

export function applyUpdateWhenSafe(doc: VisibilitySource, location: ReloadTarget, clock: Clock, startedAt: number, freshMs: number = freshStartMs): boolean {
  if (!ready) return false
  if (doc.visibilityState !== 'visible' || clock.now() - startedAt <= freshMs) {
    ready = false
    location.reload()
    return true
  }
  return false
}

export function watchForTakeover(workers: ControllerSource, doc: VisibilitySource, location: ReloadTarget, clock: Clock, freshMs: number = freshStartMs): void {
  const startedAt = clock.now()
  let hadController = workers.controller !== null && workers.controller !== undefined
  workers.addEventListener('controllerchange', () => {
    if (!hadController) {
      hadController = true
      return
    }
    ready = true
    applyUpdateWhenSafe(doc, location, clock, startedAt, freshMs)
  })
  doc.addEventListener('visibilitychange', () => {
    applyUpdateWhenSafe(doc, location, clock, startedAt, freshMs)
  })
}
