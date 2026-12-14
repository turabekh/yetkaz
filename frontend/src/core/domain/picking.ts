import type { PickLine, PickQueueItem } from '../api/picking'
import { storeTimeZone } from './audit'
import { toMilli } from './quantity'

export interface ZoneGroup {
  zone: string | null
  lines: PickLine[]
}

export function groupByZone(lines: readonly PickLine[]): ZoneGroup[] {
  const groups: ZoneGroup[] = []
  for (const line of lines) {
    const last = groups[groups.length - 1]
    if (last && last.zone === line.zone) last.lines.push(line)
    else groups.push({ zone: line.zone, lines: [line] })
  }
  return groups
}

export function progressOf(lines: readonly PickLine[]): { done: number; total: number; left: number } {
  const done = lines.filter((line) => line.status !== 'pending').length
  return { done, total: lines.length, left: lines.length - done }
}

export function sortQueue(items: readonly PickQueueItem[], myId: string | null): PickQueueItem[] {
  const mine = (item: PickQueueItem) => (myId !== null && item.picker?.id === myId ? 0 : 1)
  return [...items].sort((a, b) => mine(a) - mine(b) || a.placed_at.localeCompare(b.placed_at))
}

const timeLocales: Record<string, string> = { uz: 'uz-Latn-UZ', ru: 'ru-RU', en: 'en-GB' }

export function formatPlacedTime(iso: string, locale: string, timeZone: string = storeTimeZone): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat(timeLocales[locale] ?? 'en-GB', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone }).format(date)
}

export function minutesSince(iso: string, now: number): number {
  const at = new Date(iso).getTime()
  return Number.isNaN(at) ? 0 : Math.max(0, Math.floor((now - at) / 60000))
}

function milliOf(value: string): number | null {
  try {
    return toMilli(value)
  } catch {
    return null
  }
}

export function isShortQty(qty: string, requested: string, step: string): boolean {
  const value = milliOf(qty)
  const wanted = milliOf(requested)
  const unit = milliOf(step)
  if (value === null || wanted === null || unit === null || unit <= 0) return false
  return value > 0 && value < wanted && value % unit === 0
}

export function canPickLess(line: Pick<PickLine, 'is_weighed' | 'requested_qty' | 'step'>): boolean {
  if (line.is_weighed) return false
  const wanted = milliOf(line.requested_qty)
  const unit = milliOf(line.step)
  return wanted !== null && unit !== null && unit > 0 && wanted > unit
}

export function shortRange(line: Pick<PickLine, 'requested_qty' | 'step'>): { step: number; min: number; max: number } {
  const unit = milliOf(line.step) ?? 1000
  const wanted = milliOf(line.requested_qty) ?? unit
  const max = Math.floor((wanted - 1) / unit) * unit
  return { step: unit / 1000, min: unit / 1000, max: Math.max(unit, max) / 1000 }
}

export function isShortPick(line: Pick<PickLine, 'is_weighed' | 'status' | 'requested_qty' | 'picked_qty'>): boolean {
  if (line.is_weighed || line.status !== 'picked' || !line.picked_qty) return false
  const picked = milliOf(line.picked_qty)
  const wanted = milliOf(line.requested_qty)
  return picked !== null && wanted !== null && picked < wanted
}
