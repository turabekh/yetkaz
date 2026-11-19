import type { PickLine, PickQueueItem } from '../api/picking'
import { storeTimeZone } from './audit'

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
