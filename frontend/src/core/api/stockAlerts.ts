import { api, type ApiClient } from './client'
import type { ProductUnit } from './products'

export type LowAlertStatus = 'low' | 'out' | 'negative'

export interface StockAlertRun {
  id: string
  generated_at: string
  low_count: number
  expiring_count: number
}

export interface LowStockAlert {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  on_hand: string
  available: string
  threshold: string
  status: LowAlertStatus
}

export interface ExpiringAlert {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  expiry_date: string
  qty: string
  days_left: number
}

export interface StockAlerts {
  run: StockAlertRun | null
  low: LowStockAlert[]
  expiring: ExpiringAlert[]
}

export interface StockAlertRunRequest {
  queued: boolean
}

export function stockAlertsApi(client: ApiClient = api) {
  return {
    get: () => client.request<StockAlerts>('/admin/stock/alerts'),
    run: () => client.request<StockAlertRunRequest>('/admin/stock/alerts/run', { method: 'POST' })
  }
}

export type StockAlertsApi = ReturnType<typeof stockAlertsApi>
