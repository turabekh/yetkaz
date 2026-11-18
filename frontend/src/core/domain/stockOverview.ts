import { milliToText, toMilli } from './quantity'
import type { MovementDocument, StockStatus } from '../api/stockOverview'
import type { ProductUnit } from '../api/products'

export type StockTone = 'done' | 'attention' | 'danger'

export const stockStatusView: Record<StockStatus, { tone: StockTone; icon: string }> = {
  in: { tone: 'done', icon: 'o_check_circle' },
  low: { tone: 'attention', icon: 'o_warning' },
  out: { tone: 'danger', icon: 'o_block' },
  negative: { tone: 'danger', icon: 'o_report' }
}

export function qtyText(qty: string): string {
  return milliToText(toMilli(qty)).replace('.', ',').replace('-', '−')
}

export function signedQtyText(qty: string): string {
  const milli = toMilli(qty)
  const text = qtyText(qty)
  return milli > 0 ? `+${text}` : text
}

export const searchDebounceMs = 300

export function showsUnit(qty: string, unit: ProductUnit): boolean {
  return (unit === 'kg' || unit === 'l') && toMilli(qty) !== 0
}

export interface MessageRef {
  key: string
  params: Record<string, string | number>
}

const numberedKinds: ReadonlySet<string> = new Set(['receipt', 'receipt_reversal', 'stocktake'])

export function documentMessage(document: MovementDocument): MessageRef {
  if (document.kind === 'other') return { key: 'productHistory.documents.other', params: { ref: document.ref_type } }
  if (numberedKinds.has(document.kind) && document.number === null) return { key: `productHistory.documentsUnnumbered.${document.kind}`, params: {} }
  return { key: `productHistory.documents.${document.kind}`, params: document.number === null ? {} : { number: document.number } }
}

export const movementTypes = ['receipt', 'sale_online', 'sale_instore', 'writeoff', 'return', 'adjust'] as const
