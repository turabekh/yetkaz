import { api, type ApiClient } from './client'

export const dashboardRanges = ['today', '7d'] as const
export type DashboardRange = (typeof dashboardRanges)[number]
export const dashboardMetrics = ['pick_time', 'delivery_time', 'instore_sales'] as const
export type DashboardMetric = (typeof dashboardMetrics)[number]

export interface DashboardSummary {
  range: DashboardRange
  from: string
  to: string
  orders: number
  voice_orders: number
  voice_share: number | null
  revenue_online: number
  revenue_instore: number
  revenue_total: number
  avg_pick_seconds: number | null
  pick_count: number
  avg_delivery_seconds: number | null
  delivery_count: number
  stock_low: number
  stock_out: number
  stock_negative: number
}

export interface DurationItem {
  order_id: string
  number: number
  start: string
  end: string
  seconds: number
  provider: 'own' | 'yandex' | null
}

export interface SaleItem {
  kind: 'sale' | 'return'
  id: string
  number: number
  at: string
  amount: number
  cashier: string | null
}

interface ItemsBase {
  range: DashboardRange
  from: string
  to: string
  count: number
}

export interface DurationItemsReport extends ItemsBase {
  metric: 'pick_time' | 'delivery_time'
  total_seconds: number | null
  avg_seconds: number | null
  items: DurationItem[]
}

export interface SalesItemsReport extends ItemsBase {
  metric: 'instore_sales'
  sales_count: number
  sales_total: number
  returns_count: number
  returns_total: number
  revenue_instore: number
  items: SaleItem[]
}

export type DashboardItemsReport = DurationItemsReport | SalesItemsReport

export function dashboardApi(client: ApiClient = api) {
  return {
    summary: (range: DashboardRange) => client.request<DashboardSummary>(`/admin/dashboard?${new URLSearchParams({ range }).toString()}`),
    items: (metric: DashboardMetric, range: DashboardRange) => client.request<DashboardItemsReport>(`/admin/dashboard/items?${new URLSearchParams({ metric, range }).toString()}`)
  }
}

export type DashboardApi = ReturnType<typeof dashboardApi>
