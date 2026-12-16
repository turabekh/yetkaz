import type { PackingSlip, PickLine } from '../api/picking'

export const minBags = 1
export const maxBags = 20

export function isResolvedLine(line: PickLine): boolean {
  if (line.request || line.weight_approval === 'pending') return false
  return line.status === 'picked' || line.status === 'substituted' || line.status === 'out'
}

export function canPack(lines: readonly PickLine[], pendingActions: number, status: string | undefined): boolean {
  return status === 'picking' && pendingActions === 0 && lines.some((line) => line.status === 'picked') && lines.every(isResolvedLine)
}

export function nothingToPack(lines: readonly PickLine[], pendingActions: number, status: string | undefined): boolean {
  return status === 'picking' && pendingActions === 0 && lines.length > 0 && lines.every(isResolvedLine) && !lines.some((line) => line.status === 'picked')
}

export function clampBags(value: number): number {
  if (!Number.isFinite(value)) return minBags
  return Math.min(maxBags, Math.max(minBags, Math.round(value)))
}

export function isPrepaid(slip: Pick<PackingSlip, 'payment_method' | 'payment_status'>): boolean {
  return (slip.payment_method === 'transfer' || slip.payment_method === 'click' || slip.payment_method === 'payme') && slip.payment_status === 'paid'
}

export function subtotalChanged(slip: Pick<PackingSlip, 'original_subtotal' | 'subtotal'>): boolean {
  return slip.original_subtotal !== null && slip.original_subtotal !== slip.subtotal
}

export function unresolvedIds(fields: Record<string, string> | null | undefined): string[] {
  return fields ? Object.keys(fields) : []
}

export type SlipBackTarget = string | { name: 'admin-order'; params: { id: string } }

export function slipBackTarget(from: unknown, orderId: string): SlipBackTarget {
  if (from === 'admin') return { name: 'admin-order', params: { id: orderId } }
  if (from === 'operations') return '/staff/operations'
  return '/staff/picking'
}

export interface ChecklistEntry {
  kind: 'list' | 'send'
  path: string
  labelKey: string
}

export function checklistEntry(status: string, orderId: string): ChecklistEntry | null {
  const base = `/staff/picking/${encodeURIComponent(orderId)}`
  if (status === 'confirmed' || status === 'picking') return { kind: 'list', path: base, labelKey: 'picking.openList' }
  if (status === 'packed') return { kind: 'send', path: `${base}/slip`, labelKey: 'picking.send.title' }
  return null
}
