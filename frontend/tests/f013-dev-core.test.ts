import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createApiClient } from '../src/core/api/client'
import {
  ageParts,
  configEntries,
  devTabFrom,
  formatDuration,
  hardLimitSecs,
  limitPercent,
  outcomeLook,
  recentRuns,
  runningRun,
  secondsSince,
  phasePercent,
  startPolling,
  type VisibilitySource
} from '../src/core/domain/dev'
import { visibleNav } from '../src/core/domain/adminNav'
import { useDevStore } from '../src/core/stores/dev'
import { makeHealth, makeSummary } from './devFixtures'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function fakeVisibility(initial = true) {
  let visible = initial
  const listeners = new Set<() => void>()
  const source: VisibilitySource = {
    isVisible: () => visible,
    subscribe: (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    }
  }
  return {
    source,
    set(next: boolean) {
      visible = next
      listeners.forEach((listener) => listener())
    },
    listenerCount: () => listeners.size
  }
}

describe('dev domain helpers', () => {
  it.each([
    [null, '–'],
    [0, '0:00'],
    [372, '6:12'],
    [5400, '1:30:00']
  ])('formats %s seconds as %s', (secs, text) => {
    expect(formatDuration(secs)).toBe(text)
  })

  it.each([
    [30, 'dev.age.seconds', 30],
    [240, 'dev.age.minutes', 4],
    [7200, 'dev.age.hours', 2],
    [172800, 'dev.age.days', 2]
  ])('describes an age of %s seconds', (secs, key, count) => {
    expect(ageParts(secs)).toEqual({ key, count })
  })

  it('maps run outcomes to tones with an icon each', () => {
    expect(outcomeLook('stopped').tone).toBe('done')
    expect(outcomeLook('cut_off').tone).toBe('attention')
    expect(outcomeLook('lost').tone).toBe('danger')
    expect(outcomeLook('running').tone).toBe('info')
  })

  it('reads the tab from the query and falls back to progress', () => {
    expect(devTabFrom('kit')).toBe('kit')
    expect(devTabFrom(['health'])).toBe('health')
    expect(devTabFrom('nope')).toBe('progress')
    expect(devTabFrom(undefined)).toBe('progress')
  })

  it('joins arrays in the kit config and computes phase percent', () => {
    expect(configEntries({ a: ['x', 'y'], b: 3 })).toEqual([
      { id: 'a', value: 'x, y' },
      { id: 'b', value: '3' }
    ])
    expect(phasePercent({ done: 9, total: 13 })).toBe(69)
    expect(phasePercent({ done: 0, total: 0 })).toBe(0)
  })

  it('shows the Dev nav entry only when the dev page is available', () => {
    expect(visibleNav(['owner']).map((item) => item.name)).not.toContain('admin-dev')
    expect(visibleNav(['owner'], undefined, true).map((item) => item.name)).toContain('admin-dev')
  })
})

describe('startPolling', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('calls at 0 s and 10 s and stops after stop', async () => {
    const task = vi.fn(() => Promise.resolve())
    const visibility = fakeVisibility()
    const stop = startPolling(task, 10_000, visibility.source)
    expect(task).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(9_999)
    expect(task).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(task).toHaveBeenCalledTimes(2)
    stop()
    await vi.advanceTimersByTimeAsync(30_000)
    expect(task).toHaveBeenCalledTimes(2)
    expect(visibility.listenerCount()).toBe(0)
  })

  it('pauses while hidden and polls again when visible', async () => {
    const task = vi.fn(() => Promise.resolve())
    const visibility = fakeVisibility()
    const stop = startPolling(task, 10_000, visibility.source)
    await vi.advanceTimersByTimeAsync(0)
    visibility.set(false)
    await vi.advanceTimersByTimeAsync(30_000)
    expect(task).toHaveBeenCalledTimes(1)
    visibility.set(true)
    expect(task).toHaveBeenCalledTimes(2)
    stop()
  })

  it('never overlaps a slow request', async () => {
    let release: () => void = () => undefined
    const task = vi.fn(() => new Promise<void>((resolve) => (release = resolve)))
    const visibility = fakeVisibility()
    const stop = startPolling(task, 10_000, visibility.source)
    await vi.advanceTimersByTimeAsync(25_000)
    visibility.set(false)
    visibility.set(true)
    expect(task).toHaveBeenCalledTimes(1)
    release()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(task).toHaveBeenCalledTimes(2)
    stop()
  })
})

describe('dev store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('loads summary and health', async () => {
    const client = createApiClient(async (url) => json(url.endsWith('/summary') ? makeSummary() : makeHealth()))
    const store = useDevStore()
    await store.refresh(client)
    expect(store.state).toBe('ready')
    expect(store.summary?.current?.id).toBe('F-013')
    expect(store.health?.app_env).toBe('dev')
  })

  it('keeps the last data and records the error when a poll fails', async () => {
    let fail = false
    const client = createApiClient(async (url) => {
      if (fail) return json({ code: 'internal' }, 500)
      return json(url.endsWith('/summary') ? makeSummary() : makeHealth())
    })
    const store = useDevStore()
    await store.refresh(client)
    fail = true
    await store.refresh(client)
    expect(store.state).toBe('ready')
    expect(store.errorCode).toBe('internal')
    expect(store.summary?.done).toBe(12)
    fail = false
    await store.refresh(client)
    expect(store.errorCode).toBeNull()
  })

  it('marks the page unavailable on dev.unavailable', async () => {
    const client = createApiClient(async () => json({ code: 'dev.unavailable' }, 404))
    const store = useDevStore()
    await store.refresh(client)
    expect(store.state).toBe('unavailable')
  })

  it('loads availability once and treats failure as unavailable', async () => {
    const fetchFn = vi.fn(async () => json({ available: true }))
    const store = useDevStore()
    await store.loadAvailability('u1', createApiClient(fetchFn))
    await store.loadAvailability('u1', createApiClient(fetchFn))
    expect(fetchFn).toHaveBeenCalledTimes(1)
    expect(store.available).toBe(true)
    setActivePinia(createPinia())
    const failing = useDevStore()
    await failing.loadAvailability('u1', createApiClient(async () => json({ code: 'internal' }, 500)))
    expect(failing.available).toBe(false)
  })

  it('resets availability on sign-out and reloads it for another user', async () => {
    let available = true
    const fetchFn = vi.fn(async () => json({ available }))
    const client = createApiClient(fetchFn)
    const store = useDevStore()
    await store.loadAvailability('u1', client)
    expect(store.available).toBe(true)
    await store.loadAvailability(null, client)
    expect(store.available).toBe(false)
    expect(store.availabilityLoaded).toBe(false)
    available = false
    await store.loadAvailability('u2', client)
    expect(fetchFn).toHaveBeenCalledTimes(2)
    expect(store.available).toBe(false)
  })

  it('reads the hard limit from config and picks the running and recent runs', () => {
    const summary = makeSummary()
    expect(hardLimitSecs(summary.config)).toBe(900)
    expect(hardLimitSecs({})).toBe(900)
    expect(hardLimitSecs({ subagent_hard_seconds: 600 })).toBe(600)
    expect(runningRun(summary.runs)?.id).toBe('r1')
    expect(runningRun([])).toBeNull()
    expect(recentRuns(Array.from({ length: 8 }, () => summary.runs[0]!))).toHaveLength(5)
    expect(limitPercent(372, 900)).toBe(41)
    expect(limitPercent(2000, 900)).toBe(100)
    expect(limitPercent(null, 900)).toBe(0)
    expect(secondsSince('2026-11-18T04:00:00Z', Date.parse('2026-11-18T04:38:00Z'))).toBe(2280)
    expect(secondsSince(null, 0)).toBeNull()
    expect(secondsSince('nope', 0)).toBeNull()
  })
})
