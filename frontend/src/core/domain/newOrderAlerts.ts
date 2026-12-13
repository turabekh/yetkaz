import type { Role } from '../api/types'

export interface AlertOrder {
  id: string
  number: number
}

export const newOrderAlertRoles: readonly Role[] = ['picker', 'operator', 'admin', 'owner']
export const newOrdersPollMs = 15000

export function newOrdersLinkFor(roles: readonly string[] | null): string | null {
  if (roles === null) return null
  if (roles.includes('admin') || roles.includes('owner')) return '/admin/orders'
  if (roles.includes('operator')) return '/staff/operations'
  if (roles.includes('picker')) return '/staff/picking'
  return null
}

export interface PreferenceStorage {
  getItem: (key: string) => string | null
  setItem: (key: string, value: string) => void
}

export const alertsPreferenceKey = 'yetkaz.staffNewOrderAlerts'

export function readAlertsEnabled(storage: PreferenceStorage | null): boolean {
  if (storage === null) return false
  try {
    return storage.getItem(alertsPreferenceKey) === 'on'
  } catch {
    return false
  }
}

export function writeAlertsEnabled(storage: PreferenceStorage | null, enabled: boolean): void {
  if (storage === null) return
  try {
    storage.setItem(alertsPreferenceKey, enabled ? 'on' : 'off')
  } catch {
    return
  }
}

export interface ObservedOrders {
  seen: string[]
  fresh: AlertOrder[]
}

export function observeNewOrders(seen: readonly string[] | null, orders: readonly AlertOrder[]): ObservedOrders {
  if (seen === null) return { seen: orders.map((order) => order.id), fresh: [] }
  const known = new Set(seen)
  const fresh: AlertOrder[] = []
  for (const order of orders) {
    if (known.has(order.id)) continue
    known.add(order.id)
    fresh.push(order)
  }
  return { seen: [...known], fresh }
}
