import { storeTimeZone } from './audit'

export const paymentNoteMin = 5
export const paymentNoteMax = 500

export function storeDay(now: Date, timeZone: string = storeTimeZone): string {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(now)
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
  return `${get('year')}-${get('month')}-${get('day')}`
}

export function noteValid(note: string): boolean {
  const length = note.trim().length
  return length >= paymentNoteMin && length <= paymentNoteMax
}

export function transferAmountReady(amount: number | null, total: number, note: string): boolean {
  if (amount === null || amount <= 0) return false
  return amount === total || noteValid(note)
}

export type AgeUnit = 'minutes' | 'hours' | 'days'

export function ageOf(seconds: number): { unit: AgeUnit; n: number } {
  const minutes = Math.max(0, Math.floor(seconds / 60))
  if (minutes < 60) return { unit: 'minutes', n: minutes }
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return { unit: 'hours', n: hours }
  return { unit: 'days', n: Math.floor(hours / 24) }
}

export type DifferenceKind = 'even' | 'short' | 'over'

export function differenceKind(difference: number): DifferenceKind {
  if (difference === 0) return 'even'
  return difference < 0 ? 'short' : 'over'
}

export function differenceLook(difference: number): { tone: 'done' | 'danger' | 'attention'; icon: string; kind: DifferenceKind } {
  const kind = differenceKind(difference)
  if (kind === 'even') return { tone: 'done', icon: 'o_check_circle', kind }
  if (kind === 'short') return { tone: 'danger', icon: 'o_remove_circle', kind }
  return { tone: 'attention', icon: 'o_add_circle', kind }
}
