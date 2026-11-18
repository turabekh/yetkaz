import { api, type ApiClient } from './client'
import type { ProductUnit } from './products'

export const stockFilters = ['all', 'low', 'out', 'negative'] as const
export type StockFilter = (typeof stockFilters)[number]

export function isStockFilter(value: string): value is StockFilter {
  return (stockFilters as readonly string[]).includes(value)
}
export type StockStatus = 'in' | 'low' | 'out' | 'negative'

export interface StockSummary {
  products: number
  low: number
  out: number
  negative: number
  stock_value: number
  products_without_cost: number
}

export interface StockRow {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  shelf_location: string | null
  on_hand: string
  reserved: string
  available: string
  threshold: string | null
  effective_threshold: string
  value: number | null
  status: StockStatus
}

export interface StockOverviewPage {
  summary: StockSummary
  items: StockRow[]
  next_cursor: string | null
}

export interface StockOverviewQuery {
  filter: StockFilter
  q: string
  categoryId: string | null
  limit: number
  cursor: string | null
}

export type MovementDocumentKind = 'receipt' | 'receipt_reversal' | 'writeoff' | 'adjustment' | 'stocktake' | 'product_import' | 'other'

export interface MovementDocument {
  kind: MovementDocumentKind
  id: string | null
  number: number | null
  ref_type: string
  label: string
  link: string | null
}

export interface StockMovement {
  id: string
  created_at: string
  type: string
  qty: string
  balance_after: string
  unit_cost: number | null
  expiry_date: string | null
  note: string | null
  user: { id: string; username: string } | null
  document: MovementDocument
}

export interface MovementProduct {
  id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  on_hand: string
}

export interface MovementPage {
  product: MovementProduct
  items: StockMovement[]
  next_cursor: string | null
}

export function stockOverviewQueryString(query: StockOverviewQuery): string {
  const params = new URLSearchParams()
  params.set('filter', query.filter)
  const q = query.q.trim()
  if (q) params.set('q', q)
  if (query.categoryId) params.set('category_id', query.categoryId)
  params.set('limit', String(query.limit))
  if (query.cursor !== null) params.set('cursor', query.cursor)
  return params.toString()
}

export function stockOverviewApi(client: ApiClient = api) {
  return {
    list: (query: StockOverviewQuery) => client.request<StockOverviewPage>(`/admin/stock?${stockOverviewQueryString(query)}`),
    movements: (productId: string, limit: number, cursor: string | null) => {
      const params = new URLSearchParams({ limit: String(limit) })
      if (cursor !== null) params.set('cursor', cursor)
      return client.request<MovementPage>(`/admin/stock/${encodeURIComponent(productId)}/movements?${params.toString()}`)
    }
  }
}

export type StockOverviewApi = ReturnType<typeof stockOverviewApi>
