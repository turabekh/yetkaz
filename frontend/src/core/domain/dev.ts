import type { DevPhase, DevRun, DevRunOutcome } from '../api/types'

export type DevTone = 'done' | 'info' | 'attention' | 'danger' | 'neutral'

export const devTabs = ['progress', 'agents', 'health', 'kit', 'components'] as const
export type DevTab = (typeof devTabs)[number]

export const devPollMs = 10_000

export function devTabFrom(value: unknown): DevTab {
  const raw: unknown = Array.isArray(value) ? value[0] : value
  return devTabs.find((tab) => tab === raw) ?? 'progress'
}

const outcomes: Record<DevRunOutcome, { tone: DevTone; icon: string }> = {
  stopped: { tone: 'done', icon: 'o_check_circle' },
  cut_off: { tone: 'attention', icon: 'o_timer_off' },
  lost: { tone: 'danger', icon: 'o_error' },
  running: { tone: 'info', icon: 'o_autorenew' }
}

export function outcomeLook(outcome: DevRunOutcome): { tone: DevTone; icon: string } {
  return outcomes[outcome]
}

export function formatDuration(secs: number | null): string {
  if (secs === null || secs < 0) return '–'
  const whole = Math.floor(secs)
  const hours = Math.floor(whole / 3600)
  const minutes = Math.floor((whole % 3600) / 60)
  const seconds = String(whole % 60).padStart(2, '0')
  return hours > 0 ? `${hours}:${String(minutes).padStart(2, '0')}:${seconds}` : `${minutes}:${seconds}`
}

export interface AgeParts {
  key: string
  count: number
}

export function ageParts(secs: number): AgeParts {
  if (secs < 60) return { key: 'dev.age.seconds', count: Math.max(0, Math.floor(secs)) }
  if (secs < 3600) return { key: 'dev.age.minutes', count: Math.floor(secs / 60) }
  if (secs < 86400) return { key: 'dev.age.hours', count: Math.floor(secs / 3600) }
  return { key: 'dev.age.days', count: Math.floor(secs / 86400) }
}

export function phasePercent(phase: Pick<DevPhase, 'done' | 'total'>): number {
  if (phase.total <= 0) return 0
  return Math.round((phase.done / phase.total) * 100)
}

export function configValue(value: unknown): string {
  if (Array.isArray(value)) return value.map((item) => configValue(item)).join(', ')
  if (value === null || value === undefined) return '–'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value as string | number | boolean)
}

export function configEntries(config: Record<string, unknown>): { id: string; value: string }[] {
  return Object.entries(config).map(([key, value]) => ({ id: key, value: configValue(value) }))
}

export interface VisibilitySource {
  isVisible: () => boolean
  subscribe: (listener: () => void) => () => void
}

export function documentVisibility(target: Document = document): VisibilitySource {
  return {
    isVisible: () => target.visibilityState !== 'hidden',
    subscribe: (listener) => {
      target.addEventListener('visibilitychange', listener)
      return () => target.removeEventListener('visibilitychange', listener)
    }
  }
}

export function startPolling(task: () => Promise<void>, intervalMs: number, visibility: VisibilitySource): () => void {
  let stopped = false
  let inFlight = false
  let timer: ReturnType<typeof setTimeout> | null = null

  function clear() {
    if (timer !== null) clearTimeout(timer)
    timer = null
  }

  function schedule() {
    clear()
    if (stopped || !visibility.isVisible()) return
    timer = setTimeout(() => void tick(), intervalMs)
  }

  async function tick() {
    timer = null
    if (stopped || inFlight || !visibility.isVisible()) return
    inFlight = true
    try {
      await task()
    } finally {
      inFlight = false
      schedule()
    }
  }

  const unsubscribe = visibility.subscribe(() => {
    if (stopped) return
    if (!visibility.isVisible()) clear()
    else if (timer === null && !inFlight) void tick()
  })

  void tick()

  return () => {
    stopped = true
    clear()
    unsubscribe()
  }
}

export const defaultHardLimitSecs = 900
export const recentRunCount = 5

export function hardLimitSecs(config: Record<string, unknown>): number {
  const value = config.subagent_hard_seconds
  return typeof value === 'number' && value > 0 ? value : defaultHardLimitSecs
}

export function runningRun(runs: DevRun[]): DevRun | null {
  return runs.find((run) => run.outcome === 'running') ?? null
}

export function recentRuns(runs: DevRun[], count: number = recentRunCount): DevRun[] {
  return runs.slice(0, count)
}

export function limitPercent(secs: number | null, limit: number): number {
  if (secs === null || limit <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((secs / limit) * 100)))
}

export function secondsSince(iso: string | null, nowMs: number): number | null {
  if (!iso) return null
  const at = Date.parse(iso)
  if (Number.isNaN(at)) return null
  return Math.max(0, Math.floor((nowMs - at) / 1000))
}

const simulationEnvs: readonly string[] = ['dev', 'test']

export function canSimulatePayments(appEnv: string | null | undefined): boolean {
  return appEnv !== null && appEnv !== undefined && simulationEnvs.includes(appEnv)
}
