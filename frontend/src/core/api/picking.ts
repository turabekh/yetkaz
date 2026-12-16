import { api, type ApiClient } from './client'
import type { ProductUnit } from './products'

export type PickLineStatus = 'pending' | 'picked' | 'out' | 'substituted'

export type WeightApproval = null | 'pending' | 'approved' | 'rejected'

export interface SubstituteOffer {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  qty: string
  price: number
  line_total: number
}

export type RequestKind = 'overweight' | 'substitute'

export interface WeightRequest {
  id: string
  kind?: RequestKind
  proposed_qty: string
  proposed_line_total: number
  expires_at?: string | null
  substitute?: SubstituteOffer | null
}

export interface PickerRef {
  id: string
  name: string | null
}

export interface PickQueueItem {
  id: string
  number: number
  placed_at: string
  customer_first_name: string | null
  item_count: number
  picked_count: number
  status: string
  picker: PickerRef | null
}

export interface OutgoingDelivery {
  provider: string
  status: string
  courier_id: string | null
  courier_name: string | null
  courier_phone: string | null
}

export interface OutgoingItem {
  id: string
  number: number
  status: string
  customer_first_name: string | null
  landmark: string | null
  total: number
  payment_method: string
  bag_count: number | null
  since: string
  delivery: OutgoingDelivery | null
}

export interface OutgoingOrders {
  to_send: OutgoingItem[]
  on_the_way: OutgoingItem[]
}

export interface PickLine {
  id: string
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
  requested_qty: string
  picked_qty: string | null
  status: PickLineStatus
  shelf_location: string | null
  zone: string | null
  barcodes: string[]
  unit_price?: number
  line_total?: number
  weight_approval?: WeightApproval
  request?: WeightRequest | null
  substitute_for?: string | null
}

export interface PickList {
  id: string
  number: number
  status: string
  customer_first_name: string | null
  placed_at: string
  substitution_policy: string | null
  note: string | null
  customer_phone?: string | null
  landmark?: string | null
  payment_method?: string
  picker: PickerRef | null
  progress: { done: number; total: number }
  lines: PickLine[]
  subtotal?: number
  delivery_fee?: number
  total?: number
  original_subtotal?: number
  overweight_pct?: number
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function pickingApi(client: ApiClient = api) {
  const base = '/staff/picking'
  const order = (id: string) => `${base}/orders/${encodeURIComponent(id)}`
  const post = <T>(path: string, body?: unknown, signal?: AbortSignal) =>
    client.request<T>(path, body === undefined ? { method: 'POST' } : { method: 'POST', body: JSON.stringify(body), headers: jsonHeaders, ...(signal ? { signal } : {}) })
  return {
    queue: () => client.request<{ items: PickQueueItem[] }>(`${base}/queue`),
    outgoing: () => client.request<OutgoingOrders>(`${base}/outgoing`),
    get: (id: string) => client.request<PickList>(order(id)),
    claim: (id: string) => post<PickList>(`${order(id)}/claim`),
    pick: (id: string, itemId: string, clientActionId: string, signal?: AbortSignal, qty: string | null = null) =>
      post<PickLine>(`${order(id)}/items/${encodeURIComponent(itemId)}/pick`, qty === null ? { client_action_id: clientActionId } : { client_action_id: clientActionId, qty }, signal),
    unpick: (id: string, itemId: string, clientActionId: string, signal?: AbortSignal) =>
      post<PickLine>(`${order(id)}/items/${encodeURIComponent(itemId)}/unpick`, { client_action_id: clientActionId }, signal),
    scan: (id: string, code: string, clientActionId: string, signal?: AbortSignal) =>
      post<PickLine>(`${order(id)}/scan`, { code, client_action_id: clientActionId }, signal),
    closeEmpty: (id: string) => post<{ order_status: string }>(`${order(id)}/close-empty`),
    out: (id: string, itemId: string, clientActionId: string, signal?: AbortSignal) =>
      post<PickLine>(`${order(id)}/items/${encodeURIComponent(itemId)}/out`, { client_action_id: clientActionId }, signal),
    substitute: (id: string, itemId: string, productId: string, qty: string, clientActionId: string, signal?: AbortSignal) =>
      post<PickLine>(`${order(id)}/items/${encodeURIComponent(itemId)}/substitute`, { product_id: productId, qty, client_action_id: clientActionId }, signal)
  }
}

export type PickingApi = ReturnType<typeof pickingApi>

export type SlipChangeKind = 'out' | 'substituted' | 'weight' | 'short'

export interface SlipLine {
  id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  requested_qty: string
  final_qty: string
  unit_price: number
  line_total: number
  status: PickLineStatus
  substitute_for_name: string | null
  substitute_for_name_ru: string | null
}

export interface SlipChange {
  kind: SlipChangeKind
  item_id: string
  name: string
  name_ru: string
  unit: ProductUnit
  from_qty: string | null
  to_qty: string | null
  substitute_name: string | null
  substitute_name_ru: string | null
  detail: string | null
}

export interface PackingSlip {
  id: string
  number: number
  status: string
  placed_at: string
  customer: { first_name: string | null; phone: string | null }
  address: { landmark: string | null; street: string | null; house: string | null; phone: string | null }
  note: string | null
  lines: SlipLine[]
  changes: SlipChange[]
  original_subtotal: number | null
  subtotal: number
  delivery_fee: number
  total: number
  payment_method: 'cash' | 'transfer' | 'click' | 'payme'
  payment_status: 'unpaid' | 'paid'
  amount_to_collect: number
  bag_count: number | null
  packed_at: string | null
  packer_name: string | null
}

export function packingApi(client: ApiClient = api) {
  const order = (id: string) => `/staff/picking/orders/${encodeURIComponent(id)}`
  return {
    pack: (id: string, bagCount: number) => client.request<PackingSlip>(`${order(id)}/pack`, { method: 'POST', body: JSON.stringify({ bag_count: bagCount }), headers: jsonHeaders }),
    slip: (id: string) => client.request<PackingSlip>(`${order(id)}/slip`)
  }
}

export type PackingApi = ReturnType<typeof packingApi>

export interface SendCourier {
  id: string
  name: string | null
  telegram_linked: boolean
  active_deliveries: number
  on_shift?: boolean | null
}

export interface SentDelivery {
  provider: string
  status: string
  courier_id: string | null
  courier_name: string | null
  courier_phone: string | null
  link_url: string | null
}

export interface SendState {
  order_status: string
  delivery: SentDelivery | null
}

export function orderSendApi(client: ApiClient = api) {
  const base = '/staff/picking'
  const order = (id: string) => `${base}/orders/${encodeURIComponent(id)}`
  const post = (path: string, body: unknown) => client.request<SendState>(path, { method: 'POST', body: JSON.stringify(body), headers: jsonHeaders })
  return {
    couriers: () => client.request<{ items: SendCourier[] }>(`${base}/couriers`),
    delivery: (id: string) => client.request<SendState>(`${order(id)}/delivery`),
    sendCourier: (id: string, courierId: string) => post(`${order(id)}/send/courier`, { courier_id: courierId }),
    sendOutside: (id: string, name: string, phone: string) => post(`${order(id)}/send/outside`, { name, phone })
  }
}

export type OrderSendApi = ReturnType<typeof orderSendApi>
