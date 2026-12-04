import { api, type ApiClient } from './client'

export const boardStatuses = ['confirmed', 'picking', 'awaiting_customer', 'packed', 'out_for_delivery', 'delivery_failed'] as const
export type BoardStatus = (typeof boardStatuses)[number]
export const boardFlags = ['late', 'stuck', 'transfer_unpaid', 'click_unpaid', 'payme_unpaid', 'awaiting_customer', 'delivery_failed'] as const
export type BoardFlag = (typeof boardFlags)[number]

export interface BoardPerson {
  id: string
  name: string | null
}

export const dispatchHolds = ['no_courier', 'yandex_manual', 'prepayment', 'needs_operator', 'error'] as const
export type DispatchHold = (typeof dispatchHolds)[number]

export interface BoardCard {
  id: string
  number: number
  status: BoardStatus
  placed_at: string
  status_since: string
  age_minutes: number
  status_minutes: number
  customer: { first_name: string | null; phone: string | null }
  landmark: string | null
  total: number
  payment_method: 'cash' | 'transfer' | 'click' | 'payme'
  amount_due: number
  payment_status: 'unpaid' | 'paid'
  picker: BoardPerson | null
  courier: (BoardPerson & { delivery_status: 'assigned' | 'picked_up' | 'delivered' | 'failed' }) | null
  pending_requests: number
  flags: BoardFlag[]
  delivery_provider?: 'own' | 'yandex' | null
  delivery_status?: string | null
  tracking_url?: string | null
  delivery_auto?: boolean
  dispatch_hold?: DispatchHold | null
}

export interface BoardColumn {
  status: BoardStatus
  count: number
  cards: BoardCard[]
}

export interface BoardThresholds {
  late_minutes: number
  stuck_minutes: number
}

export interface Board {
  version: string
  generated_at: string
  thresholds: BoardThresholds
  summary: { delivered_today: number; cancelled_today: number }
  columns: BoardColumn[]
}

export function operationsApi(client: ApiClient = api) {
  return {
    board: () => client.request<Board>('/staff/operations/board'),
    version: () => client.request<{ version: string }>('/staff/operations/board/version')
  }
}

export type OperationsApi = ReturnType<typeof operationsApi>
