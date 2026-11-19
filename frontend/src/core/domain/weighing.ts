import { milliToText, toMilli } from './quantity'

export type PadKey = '0' | '1' | '2' | '3' | '4' | '5' | '6' | '7' | '8' | '9' | ',' | 'back'

export const padKeys: readonly PadKey[] = ['1', '2', '3', '4', '5', '6', '7', '8', '9', ',', '0', 'back']
export const maxWeightDigits = 5
export const maxWeightDecimals = 3

export function pressPad(entry: string, key: PadKey): string {
  if (key === 'back') return entry.slice(0, -1)
  const [whole = '', fraction] = entry.split(',')
  if (key === ',') {
    if (fraction !== undefined) return entry
    return whole === '' ? '0,' : `${entry},`
  }
  if (fraction !== undefined) return fraction.length >= maxWeightDecimals ? entry : `${entry}${key}`
  if (whole === '0') return key
  return whole.length >= maxWeightDigits ? entry : `${entry}${key}`
}

export function entryToQty(entry: string): string | null {
  const match = /^(\d+)(?:,(\d{0,3}))?$/.exec(entry)
  if (!match) return null
  const milli = toMilli(`${match[1] ?? '0'}.${match[2] ?? ''}`)
  return milli > 0 ? (milli / 1000).toFixed(3) : null
}

export function qtyToEntry(qty: string | null): string {
  return qty === null ? '' : milliToText(toMilli(qty)).replace('.', ',')
}

export function weighedLineTotal(qty: string | null, unitPrice: number): number | null {
  if (qty === null) return null
  const milli = toMilli(qty)
  return Math.floor((milli * unitPrice + 500) / 1000)
}

export function isOverweight(qty: string, requested: string, pct: number): boolean {
  return toMilli(qty) * 100 > toMilli(requested) * (100 + pct)
}

export function overweightPercent(qty: string, requested: string): number {
  const base = toMilli(requested)
  if (base <= 0) return 0
  return Math.floor(((toMilli(qty) - base) * 200 + base) / (2 * base))
}
