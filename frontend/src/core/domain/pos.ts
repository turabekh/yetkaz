import type { PosPayment, PosPaymentMode } from '../api/pos'
import { parseReceived } from './quickSell'

export const posPaymentModes: readonly PosPaymentMode[] = ['cash', 'card', 'split']

export function parseCash(text: string): number | null {
  return parseReceived(text)
}

export function digitsOnly(text: string): string {
  return text.replace(/\D/g, '').slice(0, 12)
}

export function otherPart(total: number, part: number): number {
  return Math.max(0, total - part)
}

export interface SplitEntry {
  side: 'cash' | 'card'
  amount: number | null
}

export function splitParts(total: number, entry: SplitEntry): { cash: number | null; card: number | null } {
  if (entry.amount === null) return { cash: null, card: null }
  const other = otherPart(total, entry.amount)
  return entry.side === 'cash' ? { cash: entry.amount, card: other } : { cash: other, card: entry.amount }
}

export function cashPartOf(mode: PosPaymentMode, total: number, split: SplitEntry): number {
  if (mode === 'cash') return total
  if (mode === 'card') return 0
  return splitParts(total, split).cash ?? 0
}

export function buildPayments(mode: PosPaymentMode, total: number, split: SplitEntry): PosPayment[] | null {
  if (total <= 0) return null
  if (mode !== 'split') return [{ method: mode, amount: total }]
  const { cash, card } = splitParts(total, split)
  if (cash === null || card === null || cash <= 0 || card <= 0 || cash + card !== total) return null
  return [
    { method: 'cash', amount: cash },
    { method: 'card', amount: card }
  ]
}

export function changeFor(tendered: number | null, cashPart: number): number | null {
  if (tendered === null || cashPart <= 0) return null
  return tendered - cashPart
}
