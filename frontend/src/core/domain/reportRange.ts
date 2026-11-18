import type { ReportRange } from '../api/reports'
import { storeTimeZone } from './audit'

export const rangePresets = ['today', 'last7', 'last30', 'thisMonth'] as const
export type RangePreset = (typeof rangePresets)[number]

export const maxRangeDays = 366

const isoDate = /^\d{4}-\d{2}-\d{2}$/

export function storeToday(now: Date = new Date(), timeZone: string = storeTimeZone): string {
  const parts = new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone }).formatToParts(now)
  const part = (type: string) => parts.find((item) => item.type === type)?.value ?? ''
  return `${part('year')}-${part('month')}-${part('day')}`
}

function dayNumber(date: string): number | null {
  if (!isoDate.test(date)) return null
  const ms = Date.parse(`${date}T00:00:00Z`)
  if (Number.isNaN(ms)) return null
  if (new Date(ms).toISOString().slice(0, 10) !== date) return null
  return Math.round(ms / 86400000)
}

function shiftDays(date: string, days: number): string {
  const ms = Date.parse(`${date}T00:00:00Z`) + days * 86400000
  return new Date(ms).toISOString().slice(0, 10)
}

export function presetRange(preset: RangePreset, now: Date = new Date()): ReportRange {
  const today = storeToday(now)
  if (preset === 'today') return { from: today, to: today }
  if (preset === 'last7') return { from: shiftDays(today, -6), to: today }
  if (preset === 'last30') return { from: shiftDays(today, -29), to: today }
  return { from: `${today.slice(0, 8)}01`, to: today }
}

export function isRangeValid(range: ReportRange): boolean {
  const from = dayNumber(range.from)
  const to = dayNumber(range.to)
  if (from === null || to === null) return false
  return from <= to && to - from + 1 <= maxRangeDays
}
