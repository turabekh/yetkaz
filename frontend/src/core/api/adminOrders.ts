import type { PackingSlip } from './picking'
import type { CourierOption, Delivery, ProblemReason } from './courier'
import { api, type ApiClient } from './client'
import type { ApprovalDecision, OrderStatus, PaymentMethod, SubstitutionPolicy } from './orders'
import type { WeightApproval, WeightRequest } from './picking'
import type { ProductUnit } from './products'
import type { Payment } from './payments'

export const adminOrderStatuses = ['confirmed', 'picking', 'awaiting_customer', 'packed', 'out_for_delivery', 'delivery_failed', 'delivered', 'cancelled'] as const
export type AdminOrderStatus = (typeof adminOrderStatuses)[number]

export const orderEventKinds = ['start_picking', 'ask_customer', 'customer_answered', 'pack', 'dispatch', 'deliver', 'fail_delivery', 'redispatch', 'cancel'] as const
export type OrderEventKind = (typeof orderEventKinds)[number]

export const orderSources = ['catalog', 'voice', 'text', 'operator'] as const
export const paymentMethods: readonly PaymentMethod[] = ['cash', 'transfer', 'click', 'payme']
export type PaymentStatus = 'unpaid' | 'paid'

export interface OrderCustomer {
  id: string
  name: string | null
  phone: string | null
}

export interface AdminOrderRow {
  id: string
  number: number
  placed_at: string
  status: OrderStatus
  customer: OrderCustomer
  total: number
  payment_method: PaymentMethod
  payment_status: PaymentStatus
  item_count: number
  source: string
}

export interface AdminOrderPage {
  items: AdminOrderRow[]
  next_cursor: string | null
  counts_by_status: Partial<Record<AdminOrderStatus, number>>
}

export interface AdminOrderItem {
  id: string
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  requested_qty: string
  picked_qty: string | null
  unit_price: number
  line_total: number
  returned_qty?: string
  status: string
  weight_approval?: WeightApproval
  request?: WeightRequest | null
}

export interface OrderTimelineEvent {
  id: string
  at: string
  from: OrderStatus | null
  to: OrderStatus
  event: string
  actor: { id: string; name: string | null; roles: string[] } | null
  note: string | null
  notification?: EventNotification | null
}

export interface EventNotification {
  status: 'sent' | 'skipped' | 'failed'
  reason: string | null
  sent_at: string | null
}

export interface AdminOrderAddress {
  lat: string | null
  lng: string | null
  landmark: string | null
  street: string | null
  house: string | null
  phone: string | null
  label: string | null
}

export interface AdminOrderDetail {
  id: string
  number: number
  status: OrderStatus
  placed_at: string
  source: string
  customer: OrderCustomer
  substitution_policy: SubstitutionPolicy
  payment_method: PaymentMethod
  payment_status: PaymentStatus
  address: AdminOrderAddress
  delivery_zone_id: string | null
  delivery_zone_name: string | null
  subtotal: number
  original_subtotal?: number
  delivery_fee: number
  total: number
  note: string | null
  items: AdminOrderItem[]
  events: OrderTimelineEvent[]
  allowed_events: OrderEventKind[]
  packing?: PackingSlip | null
  delivery?: Delivery | null
  payments?: Payment[]
  amount_paid?: number
  amount_due?: number
  overpaid?: number
  refund_due?: number
  cancelled_at?: string | null
  cancel_reason?: string | null
}

export interface AdminOrderQuery {
  statuses: readonly AdminOrderStatus[]
  from: string | null
  to: string | null
  q: string
  source: string | null
  paymentMethod: PaymentMethod | null
  paymentStatus: PaymentStatus | null
  limit: number
  cursor: string | null
}

export function adminOrderQueryString(query: AdminOrderQuery): string {
  const params = new URLSearchParams()
  for (const status of query.statuses) params.append('status', status)
  if (query.from) params.set('from', query.from)
  if (query.to) params.set('to', query.to)
  const q = query.q.trim()
  if (q) params.set('q', q)
  if (query.source) params.set('source', query.source)
  if (query.paymentMethod) params.set('payment_method', query.paymentMethod)
  if (query.paymentStatus) params.set('payment_status', query.paymentStatus)
  params.set('limit', String(query.limit))
  if (query.cursor !== null) params.set('cursor', query.cursor)
  return params.toString()
}

export interface YandexAssignInput {
  tracking_url?: string
  external_id?: string
  fee?: number
}

export interface YandexEstimate {
  price: number
  eta_minutes: number | null
  distance_meters: number | null
}

export type YandexStep = 'picked-up' | 'delivered'

const jsonHeaders = { 'Content-Type': 'application/json' }

export function adminOrdersApi(client: ApiClient = api) {
  const path = (id: string) => `/admin/orders/${encodeURIComponent(id)}`
  return {
    list: (query: AdminOrderQuery) => client.request<AdminOrderPage>(`/admin/orders?${adminOrderQueryString(query)}`),
    get: (id: string) => client.request<AdminOrderDetail>(path(id)),
    transition: (id: string, event: OrderEventKind, reason: string | null) =>
      client.request<AdminOrderDetail>(`${path(id)}/events`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(reason ? { event, reason } : { event }) }),
    override: (id: string, toStatus: AdminOrderStatus, reason: string) =>
      client.request<AdminOrderDetail>(`${path(id)}/override`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify({ to_status: toStatus, reason }) }),
    couriers: () => client.request<{ items: CourierOption[] }>('/admin/couriers'),
    assign: (id: string, courierId: string) =>
      client.request<AdminOrderDetail>(`${path(id)}/delivery`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify({ courier_id: courierId }) }),
    assignOutside: (id: string, name: string, phone: string) =>
      client.request<AdminOrderDetail>(`${path(id)}/delivery/outside`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify({ name, phone }) }),
    assignYandex: (id: string, input: YandexAssignInput) =>
      client.request<AdminOrderDetail>(`${path(id)}/delivery/yandex`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(input) }),
    estimateYandex: (id: string) =>
      client.request<YandexEstimate>(`${path(id)}/delivery/yandex/estimate`, { method: 'POST' }),
    yandexStep: (id: string, step: YandexStep) =>
      client.request<AdminOrderDetail>(`${path(id)}/delivery/yandex/${step}`, { method: 'POST' }),
    yandexFailed: (id: string, reason: ProblemReason, note: string | null) =>
      client.request<AdminOrderDetail>(`${path(id)}/delivery/yandex/failed`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(note ? { reason, note } : { reason }) }),
    answer: (id: string, requestId: string, decision: ApprovalDecision, note: string | null) =>
      client.request<AdminOrderDetail>(`${path(id)}/approvals/${encodeURIComponent(requestId)}`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(note ? { decision, note } : { decision }) })
  }
}

export type AdminOrdersApi = ReturnType<typeof adminOrdersApi>
