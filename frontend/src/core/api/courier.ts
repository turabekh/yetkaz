import { api, type ApiClient } from './client'
import type { OrderStatus, PaymentMethod } from './orders'

export const deliveryStatuses = ['assigned', 'picked_up', 'delivered', 'failed', 'cancelled', 'reassigned'] as const
export type DeliveryStatus = (typeof deliveryStatuses)[number]
export const problemReasons = ['no_answer', 'wrong_address', 'refused', 'other'] as const
export type ProblemReason = (typeof problemReasons)[number]

export interface CourierOption {
  id: string
  name: string | null
  telegram_linked: boolean
  active_deliveries: number
  on_shift?: boolean
}

export interface DeliveryAddress {
  lat: string | null
  lng: string | null
  landmark: string | null
  street: string | null
  house: string | null
  phone: string | null
}

export interface Delivery {
  id: string
  order_id: string
  order_number: number
  order_status: OrderStatus
  provider: 'own' | 'yandex' | 'outside'
  courier_name?: string | null
  courier_phone?: string | null
  link_url?: string | null
  auto?: boolean
  tracking_url?: string | null
  external_id?: string | null
  fee?: number | null
  booking?: 'manual' | 'api'
  external_status?: string | null
  status: DeliveryStatus
  courier: { id: string; name: string | null; phone: string | null } | null
  customer_first_name: string | null
  customer_phone: string | null
  address: DeliveryAddress
  bag_count: number | null
  payment_method: PaymentMethod
  payment_status: 'unpaid' | 'paid'
  total: number
  amount_to_collect: number
  cash_expected: number | null
  cash_collected: number | null
  problem: { reason: ProblemReason; note: string | null } | null
  assigned_at: string | null
  picked_up_at: string | null
  delivered_at: string | null
  failed_at: string | null
}

export interface DeliveryList {
  items: Delivery[]
  cash_total: number
  on_shift?: boolean
}

export interface ShiftState {
  on_shift: boolean
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function courierApi(client: ApiClient = api) {
  const path = (id: string) => `/staff/courier/deliveries/${encodeURIComponent(id)}`
  return {
    list: () => client.request<DeliveryList>('/staff/courier/deliveries'),
    setShift: (onShift: boolean) =>
      client.request<ShiftState>('/staff/courier/shift', { method: 'POST', headers: jsonHeaders, body: JSON.stringify({ on_shift: onShift }) }),
    take: (orderId: string) => client.request<Delivery>(`/staff/courier/orders/${encodeURIComponent(orderId)}/take`, { method: 'POST' }),
    pickedUp: (id: string) => client.request<Delivery>(`${path(id)}/picked-up`, { method: 'POST' }),
    delivered: (id: string, cash: number | null) =>
      client.request<Delivery>(`${path(id)}/delivered`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(cash === null ? {} : { cash_collected: cash }) }),
    problem: (id: string, reason: ProblemReason, note: string | null) =>
      client.request<Delivery>(`${path(id)}/problem`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(note ? { reason, note } : { reason }) })
  }
}

export type CourierApi = ReturnType<typeof courierApi>
