export type ElapsedKey = 'minutes' | 'hours' | 'hoursMinutes' | 'days' | 'daysHours'

export interface Elapsed {
  key: ElapsedKey
  d: number
  h: number
  m: number
}

type Translate = (key: string, params: Record<string, unknown>) => string

export function elapsedParts(totalMinutes: number): Elapsed {
  const total = Number.isFinite(totalMinutes) ? Math.max(0, Math.floor(totalMinutes)) : 0
  const d = Math.floor(total / 1440)
  const h = Math.floor((total % 1440) / 60)
  const m = total % 60
  if (d > 0) return { key: h > 0 ? 'daysHours' : 'days', d, h, m }
  if (h > 0) return { key: m > 0 ? 'hoursMinutes' : 'hours', d, h, m }
  return { key: 'minutes', d, h, m }
}

export function formatElapsed(t: Translate, totalMinutes: number): string {
  const parts = elapsedParts(totalMinutes)
  return t(`elapsed.${parts.key}`, { d: parts.d, h: parts.h, m: parts.m })
}
