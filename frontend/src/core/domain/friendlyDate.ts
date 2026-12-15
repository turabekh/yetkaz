import { storeTimeZone } from './audit'

export type FriendlyDate =
  | { kind: 'today'; time: string }
  | { kind: 'yesterday'; time: string }
  | { kind: 'date'; day: number; month: number; time: string }
  | { kind: 'dateYear'; day: number; month: number; year: number; time: string }

interface ZonedParts {
  year: number
  month: number
  day: number
  time: string
}

function zonedParts(date: Date, timeZone: string): ZonedParts {
  const parts = new Intl.DateTimeFormat('en-GB', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone }).formatToParts(date)
  const pick = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
  return { year: Number(pick('year')), month: Number(pick('month')), day: Number(pick('day')), time: `${pick('hour')}:${pick('minute')}` }
}

export function friendlyDate(iso: string, now: Date, timeZone: string = storeTimeZone): FriendlyDate | null {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return null
  const then = zonedParts(date, timeZone)
  const today = zonedParts(now, timeZone)
  const days = Math.round((Date.UTC(today.year, today.month - 1, today.day) - Date.UTC(then.year, then.month - 1, then.day)) / 86_400_000)
  if (days === 0) return { kind: 'today', time: then.time }
  if (days === 1) return { kind: 'yesterday', time: then.time }
  if (then.year === today.year) return { kind: 'date', day: then.day, month: then.month, time: then.time }
  return { kind: 'dateYear', day: then.day, month: then.month, year: then.year, time: then.time }
}
