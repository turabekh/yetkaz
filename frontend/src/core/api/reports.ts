import { api, type ApiClient, type DownloadedFile } from './client'
import type { ProductUnit } from './products'

export const reportKinds = ['sales-by-day', 'sales-by-category', 'sales-by-product', 'top-sellers', 'slow-movers', 'stock-valuation'] as const
export type ReportKind = (typeof reportKinds)[number]

export function isReportKind(value: string): value is ReportKind {
  return (reportKinds as readonly string[]).includes(value)
}

export function reportUsesRange(kind: ReportKind): boolean {
  return kind !== 'stock-valuation'
}

export interface ReportRange {
  from: string
  to: string
}

export interface SalesTotals {
  sales_count: number
  lines: number
  qty: string
  revenue: number
  cost_known: number
  margin: number | null
  lines_without_cost: number
}

export interface SalesDayRow {
  date: string
  sales_count: number
  revenue: number
  cost_known: number
  margin: number | null
  lines: number
  lines_without_cost: number
}

export interface SalesCategoryRow {
  category_id: string | null
  category_name_uz: string | null
  category_name_ru: string | null
  qty: string
  revenue: number
  cost_known: number
  margin: number | null
  lines: number
  lines_without_cost: number
}

export interface SalesProductRow {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  qty: string
  revenue: number
  cost_known: number
  margin: number | null
  lines: number
  lines_without_cost: number
}

export interface SlowMoverRow {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  on_hand: string
  sold_qty: string
  last_sold_at: string | null
  days_since_last_sale: number | null
}

export interface ValuationRow {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  category_id: string | null
  category_name_uz: string | null
  category_name_ru: string | null
  on_hand: string
  last_cost: number | null
  value: number | null
}

export interface SalesByDayReport { range: ReportRange; items: SalesDayRow[]; totals: SalesTotals }
export interface SalesByCategoryReport { range: ReportRange; items: SalesCategoryRow[]; totals: SalesTotals }
export interface SalesByProductReport { range: ReportRange; items: SalesProductRow[]; totals: SalesTotals; next_cursor: string | null }
export interface TopSellersReport { range: ReportRange; by: 'revenue' | 'qty'; items: SalesProductRow[] }
export interface SlowMoversReport { range: ReportRange; items: SlowMoverRow[] }
export interface StockValuationReport {
  as_of: string
  items: ValuationRow[]
  totals: { products: number; value: number; products_without_cost: number }
}

export type ReportData =
  | { kind: 'sales-by-day'; report: SalesByDayReport }
  | { kind: 'sales-by-category'; report: SalesByCategoryReport }
  | { kind: 'sales-by-product'; report: SalesByProductReport }
  | { kind: 'top-sellers'; report: TopSellersReport }
  | { kind: 'slow-movers'; report: SlowMoversReport }
  | { kind: 'stock-valuation'; report: StockValuationReport }


export interface ReportQuery {
  range: ReportRange
  limit?: number
  cursor?: string | null
}

export function reportQueryString(kind: ReportKind, query: ReportQuery, extra: Record<string, string> = {}): string {
  const params = new URLSearchParams()
  if (reportUsesRange(kind)) {
    params.set('from', query.range.from)
    params.set('to', query.range.to)
  }
  if (query.limit !== undefined) params.set('limit', String(query.limit))
  if (query.cursor) params.set('cursor', query.cursor)
  for (const [key, value] of Object.entries(extra)) params.set(key, value)
  return params.toString()
}

export function reportCsvPath(kind: ReportKind, range: ReportRange, lang: string): string {
  return `/admin/reports/${kind}?${reportQueryString(kind, { range }, { format: 'csv', lang })}`
}

export function reportsApi(client: ApiClient = api) {
  const get = <T>(kind: ReportKind, query: ReportQuery) => client.request<T>(`/admin/reports/${kind}?${reportQueryString(kind, query)}`)
  return {
    salesByDay: (range: ReportRange) => get<SalesByDayReport>('sales-by-day', { range }),
    salesByCategory: (range: ReportRange) => get<SalesByCategoryReport>('sales-by-category', { range }),
    salesByProduct: (range: ReportRange, limit: number, cursor: string | null) => get<SalesByProductReport>('sales-by-product', { range, limit, cursor }),
    topSellers: (range: ReportRange) => get<TopSellersReport>('top-sellers', { range }),
    slowMovers: (range: ReportRange) => get<SlowMoversReport>('slow-movers', { range }),
    stockValuation: () => get<StockValuationReport>('stock-valuation', { range: { from: '', to: '' } }),
    exportCsv: (kind: ReportKind, range: ReportRange, lang: string): Promise<DownloadedFile> => client.download(reportCsvPath(kind, range, lang))
  }
}

export type ReportsApi = ReturnType<typeof reportsApi>
