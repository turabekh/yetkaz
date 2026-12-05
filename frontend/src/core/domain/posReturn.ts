import type { RefundMethod, ReturnableLine, ReturnInput } from '../api/pos'
import { milliToText, toMilli } from './quantity'
import { lineTotal } from './quickSell'

export const REASON_MIN = 3
export const REASON_MAX = 500

export function isWeighedUnit(unit: string): boolean {
  return unit !== 'piece' && unit !== 'pack'
}

export function returnableMilli(line: ReturnableLine): number {
  return Math.max(0, toMilli(line.qty) - toMilli(line.returned_qty))
}

export function parseReturnQty(text: string, line: ReturnableLine): number | null {
  const normalised = text.trim().replace(',', '.')
  if (normalised === '') return 0
  const pattern = isWeighedUnit(line.unit) ? /^\d{1,9}(\.\d{0,3})?$/ : /^\d{1,9}$/
  if (!pattern.test(normalised)) return null
  const milli = toMilli(normalised)
  return milli <= returnableMilli(line) ? milli : null
}

export function stepReturnQty(currentMilli: number, line: ReturnableLine, direction: 1 | -1): number {
  const next = currentMilli + direction * 1000
  return Math.min(Math.max(0, next), returnableMilli(line))
}

export function refundForLine(line: ReturnableLine, milli: number): number {
  if (milli <= 0) return 0
  const already = toMilli(line.returned_qty)
  return lineTotal(already + milli, line.unit_price) - lineTotal(already, line.unit_price)
}

export function refundPreview(lines: ReturnableLine[], picked: Record<string, number>): number {
  return lines.reduce((sum, line) => sum + refundForLine(line, picked[line.id] ?? 0), 0)
}

export function normaliseReason(text: string): string {
  return text.replace(/\s+/g, ' ').trim()
}

export function reasonValid(text: string): boolean {
  const reason = normaliseReason(text)
  return reason.length >= REASON_MIN && reason.length <= REASON_MAX
}

export function buildReturnPayload(
  clientId: string,
  saleId: string,
  lines: ReturnableLine[],
  picked: Record<string, number>,
  refundMethod: RefundMethod,
  reason: string
): ReturnInput | null {
  const chosen = lines
    .filter((line) => (picked[line.id] ?? 0) > 0)
    .map((line) => ({ line, milli: picked[line.id] ?? 0 }))
  if (chosen.length === 0 || !reasonValid(reason)) return null
  if (chosen.some(({ line, milli }) => milli > returnableMilli(line))) return null
  return {
    client_id: clientId,
    sale_id: saleId,
    refund_method: refundMethod,
    reason: normaliseReason(reason),
    lines: chosen.map(({ line, milli }) => ({ sale_line_id: line.id, qty: milliToText(milli) }))
  }
}
