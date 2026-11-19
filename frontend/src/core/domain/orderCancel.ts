import type { OrderStatus } from '../api/orders'

export const cancelReasonMax = 300

export function customerCanCancel(status: OrderStatus): boolean {
  return status === 'confirmed'
}

export function cancelReasonValid(reason: string): boolean {
  return reason.trim().length <= cancelReasonMax
}

export function hasReturned(qty: string | null | undefined): boolean {
  return qty !== null && qty !== undefined && Number(qty) > 0
}

export function parseRefundAmount(text: string, due: number): number | null {
  const cleaned = text.replace(/\s/g, '')
  if (!/^\d+$/.test(cleaned)) return null
  const amount = Number(cleaned)
  return Number.isSafeInteger(amount) && amount >= 1 && amount <= due ? amount : null
}

export const refundNoteMax = 500

export function isRefund(payment: { kind?: string }): boolean {
  return payment.kind === 'refund'
}

export function cancelledByOverride(order: { status: string; cancel_reason?: string | null; events: { to: string; event: string }[] }): boolean {
  if (order.status !== 'cancelled' || order.cancel_reason) return false
  const last = [...order.events].reverse().find((event) => event.to === 'cancelled')
  return last?.event === 'override'
}
