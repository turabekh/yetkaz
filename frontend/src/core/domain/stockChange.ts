import { milliToText, toMilli } from './quantity'

export type StockMode = 'writeoff' | 'adjust'
export type AdjustDirection = 'up' | 'down'

export const noteMaxLength = 500

export type QtyProblem = 'qty_invalid' | 'qty_step'

export function qtyProblem(text: string, step: string, weighed = false): QtyProblem | null {
  const trimmed = text.trim().replace(',', '.')
  if (!/^\d+(\.\d{1,3})?$/.test(trimmed)) return 'qty_invalid'
  const milli = toMilli(trimmed)
  if (milli <= 0 || milli > 999_999_999_999) return 'qty_invalid'
  const stepMilli = toMilli(step)
  if (!weighed && stepMilli > 0 && milli % stepMilli !== 0) return 'qty_step'
  return null
}

export function normalisedQty(text: string): string {
  return milliToText(toMilli(text.trim().replace(',', '.')))
}

export function noteRequired(mode: StockMode, reason: string | null): boolean {
  return mode === 'adjust' || reason === 'other'
}

export function signedChange(mode: StockMode, direction: AdjustDirection, qty: string): string {
  const milli = toMilli(normalisedQty(qty))
  return milliToText(mode === 'writeoff' || direction === 'down' ? -milli : milli)
}

export function onHandAfter(onHand: string, signedQty: string): string {
  return milliToText(toMilli(onHand) + toMilli(signedQty))
}
