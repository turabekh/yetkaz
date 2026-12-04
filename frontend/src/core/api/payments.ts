import { api, type ApiClient } from './client'
import type { OrderStatus } from './orders'

export const refundMethods = ['cash', 'transfer', 'click', 'payme'] as const
export type RefundMethod = (typeof refundMethods)[number]

export interface PersonRef {
  id: string
  name: string | null
}

export interface AwaitingTransfer {
  order_id: string
  number: number
  placed_at: string
  status: OrderStatus
  total: number
  amount_paid: number
  amount_due: number
  customer: { id: string; name: string | null; phone: string | null }
  age_seconds: number
}

export interface Payment {
  id: string
  order_id: string
  method: 'cash' | 'transfer' | 'click' | 'payme'
  kind?: 'payment' | 'refund'
  amount: number
  status: 'received' | 'voided'
  received_at: string
  received_by: PersonRef | null
  delivery_id: string | null
  note: string | null
  voided_at: string | null
  void_reason: string | null
}

export interface CashHandover {
  id: string
  received: number
  difference: number
  collected_at_confirmation: number
  stale: boolean
  note: string | null
  confirmed_at: string
  confirmed_by: PersonRef | null
}

export interface CourierCash {
  courier: PersonRef
  deliveries: number
  expected: number
  collected: number
  difference: number
  handover: CashHandover | null
}

export interface CashTotals {
  deliveries: number
  expected: number
  collected: number
  difference: number
  received: number
  handed_in: number
}

export interface CashReport {
  day: string
  items: CourierCash[]
  totals: CashTotals
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function paymentsApi(client: ApiClient = api) {
  return {
    awaiting: () => client.request<{ items: AwaitingTransfer[] }>('/admin/payments/awaiting-transfers'),
    markTransfer: (orderId: string, amount: number, note: string | null) => {
      const body: { amount: number; note?: string } = { amount }
      if (note) body.note = note
      return client.request<Payment>(`/admin/orders/${encodeURIComponent(orderId)}/payments/transfer`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(body) })
    },
    void: (paymentId: string, reason: string) =>
      client.request<Payment>(`/admin/payments/${encodeURIComponent(paymentId)}/void`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify({ reason }) }),
    refund: (orderId: string, amount: number, method: RefundMethod, note: string | null) =>
      client.request<Payment>(`/admin/orders/${encodeURIComponent(orderId)}/refund`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(note ? { amount, method, note } : { amount, method }) }),
    cashReport: (day: string) => client.request<CashReport>(`/admin/cash/report?day=${encodeURIComponent(day)}`),
    handover: (courierId: string, day: string, received: number, note: string | null) =>
      client.request<CourierCash>('/admin/cash/handovers', { method: 'POST', headers: jsonHeaders, body: JSON.stringify(note ? { courier_id: courierId, day, received, note } : { courier_id: courierId, day, received }) })
  }
}

export type PaymentsApi = ReturnType<typeof paymentsApi>
