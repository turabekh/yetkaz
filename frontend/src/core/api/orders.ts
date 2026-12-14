import { api, type ApiClient } from './client'

export type SubstitutionPolicy = 'call_me' | 'best_match' | 'no_substitute'
export type PaymentMethod = 'cash' | 'transfer' | 'click' | 'payme'
export type OrderStatus = 'draft' | 'confirmed' | 'picking' | 'awaiting_customer' | 'packed' | 'out_for_delivery' | 'delivery_failed' | 'delivered' | 'cancelled'

export interface OrderAddress {
  lat: string
  lng: string
  landmark: string
  street: string | null
  house: string | null
  phone: string
  label: string | null
}

import type { WeightApproval, WeightRequest } from './picking'

export interface OrderItem {
  id?: string
  picked_qty?: string | null
  weight_approval?: WeightApproval
  substitute_for?: string | null
  request?: WeightRequest | null
  product_id: string
  name_uz: string
  name_ru: string
  unit: string
  requested_qty: string
  unit_price: number
  line_total: number
  status: string
}

export interface Order {
  id: string
  number: number
  status: OrderStatus
  placed_at: string
  timeline?: OrderTimelineEntry[]
  version?: string
  substitution_policy: SubstitutionPolicy
  payment_method: PaymentMethod
  payment_status: 'unpaid' | 'paid'
  amount_paid?: number
  amount_due?: number
  address: OrderAddress
  delivery_zone_name: string | null
  subtotal: number
  original_subtotal?: number
  delivery_fee: number
  total: number
  note: string | null
  items: OrderItem[]
  tracking_url?: string | null
  delivery_provider?: 'yandex' | null
  unread_messages?: number
}

export type ApprovalDecision = 'approve' | 'reject'

export interface OrderTimelineEntry {
  status: OrderStatus
  at: string
  reason: string | null
}

export interface OrderStatusPoll {
  status: OrderStatus
  version: string
  changed: boolean
}

export interface CheckoutOptions {
  payment_methods: PaymentMethod[]
  transfer_card: string | null
  click_available?: boolean
  payme_available?: boolean
  min_total: number
  ordering_enabled: boolean
  substitution_policies: SubstitutionPolicy[]
  default_address: { id: string; landmark: string; phone: string; label: string | null } | null
  store_phone?: string | null
}

export interface PlaceOrderInput {
  client_id: string
  address_id: string
  substitution_policy: SubstitutionPolicy
  payment_method: PaymentMethod
  note?: string
  expected_total?: number
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function ordersApi(client: ApiClient = api) {
  return {
    options: () => client.request<CheckoutOptions>('/checkout/options'),
    place: (input: PlaceOrderInput) => client.request<Order>('/orders', { method: 'POST', headers: jsonHeaders, body: JSON.stringify(input) }),
    list: (cursor: string | null = null) =>
      client.request<{ items: Order[]; next_cursor: string | null }>(cursor ? `/orders?cursor=${encodeURIComponent(cursor)}` : '/orders'),
    get: (id: string) => client.request<Order>(`/orders/${encodeURIComponent(id)}`),
    status: (id: string, sinceVersion: string | null) =>
      client.request<OrderStatusPoll>(`/orders/${encodeURIComponent(id)}/status${sinceVersion === null ? '' : `?since_version=${encodeURIComponent(sinceVersion)}`}`),
    cancel: (id: string, reason: string | null) =>
      client.request<Order>(`/orders/${encodeURIComponent(id)}/cancel`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(reason ? { reason } : {}) }),
    clickLink: (id: string) => client.request<{ url: string }>(`/orders/${encodeURIComponent(id)}/click-link`),
    paymeLink: (id: string) => client.request<{ url: string }>(`/orders/${encodeURIComponent(id)}/payme-link`),
    answer: (id: string, requestId: string, decision: ApprovalDecision) =>
      client.request<Order>(`/orders/${encodeURIComponent(id)}/approvals/${encodeURIComponent(requestId)}`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify({ decision }) })
  }
}

export type OrdersApi = ReturnType<typeof ordersApi>
