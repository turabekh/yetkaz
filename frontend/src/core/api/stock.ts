import { api, type ApiClient } from './client'
import type { ProductUnit } from './products'

export const writeoffReasons = ['damaged', 'expired', 'lost', 'other'] as const
export type WriteoffReason = (typeof writeoffReasons)[number]
export type StockDocumentKind = 'writeoff' | 'adjustment'

export interface StockDocument {
  id: string
  kind: StockDocumentKind
  product_id: string
  qty: string
  reason: string | null
  note: string | null
  created_by: string | null
  created_at: string
  name_uz: string | null
  name_ru: string | null
  unit: ProductUnit | null
}

export interface StockLevel {
  product_id: string
  on_hand: string
  reserved: string
  available: string
}

export interface StockDocumentResult {
  document: StockDocument
  level: StockLevel
}

export interface StockDocumentPage {
  items: StockDocument[]
  next_cursor: string | null
}

export interface WriteoffInput {
  product_id: string
  qty: string
  reason: WriteoffReason
  note: string | null
}

export interface AdjustmentInput {
  product_id: string
  qty: string
  note: string
}

export interface StockDocumentQuery {
  productId: string | null
  limit: number
  cursor: string | null
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function stockDocumentQueryString(query: StockDocumentQuery): string {
  const params = new URLSearchParams()
  if (query.productId) params.set('product_id', query.productId)
  params.set('limit', String(query.limit))
  if (query.cursor !== null) params.set('cursor', query.cursor)
  return params.toString()
}

export function stockApi(client: ApiClient = api) {
  const post = <T>(path: string, body: unknown) =>
    client.request<T>(path, { method: 'POST', body: JSON.stringify(body), headers: jsonHeaders })
  return {
    writeOff: (input: WriteoffInput) => post<StockDocumentResult>('/admin/stock/writeoffs', input),
    adjust: (input: AdjustmentInput) => post<StockDocumentResult>('/admin/stock/adjustments', input),
    level: (productId: string) => client.request<StockLevel>(`/admin/stock/levels/${encodeURIComponent(productId)}`),
    documents: (query: StockDocumentQuery) => client.request<StockDocumentPage>(`/admin/stock/documents?${stockDocumentQueryString(query)}`)
  }
}

export type StockApi = ReturnType<typeof stockApi>
