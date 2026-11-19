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
    get: (id: string) => client.request<PickList>(order(id)),
    claim: (id: string) => post<PickList>(`${order(id)}/claim`),
    pick: (id: string, itemId: string, clientActionId: string, signal?: AbortSignal, qty: string | null = null) =>
      post<PickLine>(`${order(id)}/items/${encodeURIComponent(itemId)}/pick`, qty === null ? { client_action_id: clientActionId } : { client_action_id: clientActionId, qty }, signal),
    unpick: (id: string, itemId: string, clientActionId: string, signal?: AbortSignal) =>
      post<PickLine>(`${order(id)}/items/${encodeURIComponent(itemId)}/unpick`, { client_action_id: clientActionId }, signal),
    scan: (id: string, code: string, clientActionId: string, signal?: AbortSignal) =>
      post<PickLine>(`${order(id)}/scan`, { code, client_action_id: clientActionId }, signal),
    out: (id: string, itemId: string, clientActionId: string, signal?: AbortSignal) =>
      post<PickLine>(`${order(id)}/items/${encodeURIComponent(itemId)}/out`, { client_action_id: clientActionId }, signal),
    substitute: (id: string, itemId: string, productId: string, qty: string, clientActionId: string, signal?: AbortSignal) =>
      post<PickLine>(`${order(id)}/items/${encodeURIComponent(itemId)}/substitute`, { product_id: productId, qty, client_action_id: clientActionId }, signal)
  }
}

export type PickingApi = ReturnType<typeof pickingApi>
