import { milliToText, toMilli } from './quantity'

export function lineTotal(qtyMilli: number, unitPrice: number): number {
  const scaled = BigInt(qtyMilli) * BigInt(unitPrice)
  const whole = scaled / 1000n
  const rest = scaled % 1000n
  return Number(rest >= 500n ? whole + 1n : whole)
}

export function changeDue(received: number | null, total: number): number | null {
  if (received === null) return null
  return received - total
}

export function parseReceived(text: string): number | null {
  const digits = text.replace(/\s/g, '')
  if (!/^\d{1,12}$/.test(digits)) return null
  return Number(digits)
}

export function parseWeight(text: string): number | null {
  const normalised = text.trim().replace(',', '.')
  if (!/^\d+(\.\d{0,3})?$/.test(normalised)) return null
  const milli = toMilli(normalised)
  return milli > 0 ? milli : null
}

export function qtyText(milli: number): string {
  return milliToText(milli)
}
