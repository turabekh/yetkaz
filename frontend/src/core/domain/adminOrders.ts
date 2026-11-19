import type { AdminOrderAddress, AdminOrderStatus, EventNotification, OrderEventKind } from '../api/adminOrders'

export const reasonMin = 5
export const reasonMax = 500

export const reasonEvents: ReadonlySet<OrderEventKind> = new Set(['cancel'])

export function needsReason(event: OrderEventKind): boolean {
  return reasonEvents.has(event)
}

export function normalizeReason(reason: string): string {
  return reason.split(/\s+/).filter(Boolean).join(' ')
}

export function reasonValid(reason: string): boolean {
  const length = normalizeReason(reason).length
  return length >= reasonMin && length <= reasonMax
}

export function overrideTargets(statuses: readonly AdminOrderStatus[], current: string): AdminOrderStatus[] {
  return statuses.filter((status) => status !== current)
}

export function hasMapPoint(address: AdminOrderAddress): address is AdminOrderAddress & { lat: string; lng: string } {
  return Boolean(address.lat?.trim() && address.lng?.trim())
}

export function hasAddress(address: AdminOrderAddress): boolean {
  return [address.landmark, address.street, address.house].some((part) => Boolean(part?.trim())) || hasMapPoint(address)
}

export function eventLabelKey(event: string): string {
  return `adminOrders.events.${event}`
}

export function mapLink(lat: string, lng: string): string {
  const params = new URLSearchParams({ mlat: lat, mlon: lng })
  return `https://www.openstreetmap.org/?${params.toString()}#map=17/${lat}/${lng}`
}

export function telLink(phone: string): string {
  return `tel:${phone.replace(/[^\d+]/g, '')}`
}

const notificationLooks = {
  sent: { tone: 'done', icon: 'o_send' },
  skipped: { tone: 'neutral', icon: 'o_do_not_disturb_on' },
  failed: { tone: 'danger', icon: 'o_error_outline' },
  pending: { tone: 'neutral', icon: 'o_schedule' }
} as const

export const knownSkipReasons = ['disabled', 'no_template', 'no_telegram', 'event_missing'] as const

export function notificationLook(notification: EventNotification | null | undefined) {
  const status = notification?.status ?? 'pending'
  const reason = notification?.reason ?? null
  const known = reason !== null && (knownSkipReasons as readonly string[]).includes(reason)
  return { ...notificationLooks[status], key: `adminOrders.notify.${status}`, reasonKey: known ? `adminOrders.notifyReasons.${reason}` : null, rawReason: known ? null : reason }
}
