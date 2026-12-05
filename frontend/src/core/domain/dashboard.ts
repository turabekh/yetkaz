import { adminOrderStatuses, orderSources, paymentMethods, type AdminOrderStatus } from '../api/adminOrders'
import { dashboardMetrics, dashboardRanges, type DashboardMetric, type DashboardRange, type DashboardSummary } from '../api/dashboard'
import type { PaymentMethod } from '../api/orders'

export interface RouteTarget {
  name: string
  params?: Record<string, string>
  query?: Record<string, string>
}

export type StockAlertFilter = 'low' | 'out' | 'negative'

export function isDashboardRange(value: unknown): value is DashboardRange {
  return typeof value === 'string' && (dashboardRanges as readonly string[]).includes(value)
}

export function isDashboardMetric(value: unknown): value is DashboardMetric {
  return typeof value === 'string' && (dashboardMetrics as readonly string[]).includes(value)
}

export function ordersLink(summary: Pick<DashboardSummary, 'from' | 'to'>, extra: Record<string, string> = {}): RouteTarget {
  return { name: 'admin-orders', query: { from: summary.from, to: summary.to, ...extra } }
}

export function dashboardLinks(summary: DashboardSummary) {
  return {
    orders: ordersLink(summary),
    voice: ordersLink(summary, { source: 'voice' }),
    revenueOnline: ordersLink(summary, { status: 'delivered' }),
    revenueInstore: itemsLink('instore_sales', summary.range),
    pick: itemsLink('pick_time', summary.range),
    delivery: itemsLink('delivery_time', summary.range),
    stock: (filter: StockAlertFilter): RouteTarget => ({ name: 'admin-stock', query: { filter } })
  }
}

export function itemsLink(metric: DashboardMetric, range: DashboardRange): RouteTarget {
  return { name: 'admin-dashboard-items', params: { metric }, query: { range } }
}

export function durationMinutes(seconds: number | null): number | null {
  if (seconds === null) return null
  if (seconds <= 0) return 0
  return Math.max(1, Math.round(seconds / 60))
}

export interface OrdersRouteFilters {
  statuses: AdminOrderStatus[]
  from: string | null
  to: string | null
  source: string | null
  paymentMethod: PaymentMethod | null
}

const routeFilterKeys = ['from', 'to', 'status', 'source', 'payment_method']
const isoDate = /^\d{4}-\d{2}-\d{2}$/

function values(raw: unknown): string[] {
  const list = Array.isArray(raw) ? raw : [raw]
  return list.filter((item): item is string => typeof item === 'string' && item !== '')
}

function first(raw: unknown): string | null {
  return values(raw)[0] ?? null
}

export function isCalendarDate(value: string | null): value is string {
  if (value === null || !isoDate.test(value)) return false
  const parsed = new Date(`${value}T00:00:00Z`)
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value
}

export function parseOrdersRouteQuery(query: Record<string, unknown>): OrdersRouteFilters | null {
  if (!routeFilterKeys.some((key) => key in query)) return null
  const statuses = [...new Set(values(query.status).filter((item): item is AdminOrderStatus => (adminOrderStatuses as readonly string[]).includes(item)))]
  const from = first(query.from)
  const to = first(query.to)
  const source = first(query.source)
  const method = first(query.payment_method)
  return {
    statuses,
    from: isCalendarDate(from) ? from : null,
    to: isCalendarDate(to) ? to : null,
    source: source !== null && (orderSources as readonly string[]).includes(source) ? source : null,
    paymentMethod: method !== null && (paymentMethods as readonly string[]).includes(method) ? (method as PaymentMethod) : null
  }
}
