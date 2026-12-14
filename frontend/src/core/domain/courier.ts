import type { Delivery, DeliveryAddress, DeliveryStatus } from '../api/courier'
import { mapLink } from './adminOrders'
import type { StatusToneName } from './orders'

export const courierPollMs = 30000
export const problemNoteMax = 500

export function isActiveDelivery(delivery: Delivery): boolean {
  return delivery.status === 'assigned' || delivery.status === 'picked_up'
}

export function collectsCash(delivery: Pick<Delivery, 'amount_to_collect'>): boolean {
  return delivery.amount_to_collect > 0
}

export function parseCash(text: string): number | null {
  const cleaned = text.replace(/\s/g, '')
  if (!/^\d{1,15}$/.test(cleaned)) return null
  const value = Number(cleaned)
  return Number.isSafeInteger(value) ? value : null
}

export function cashDifference(delivery: Pick<Delivery, 'cash_collected' | 'cash_expected' | 'amount_to_collect'>): number {
  if (delivery.cash_collected === null) return 0
  return delivery.cash_collected - (delivery.cash_expected ?? delivery.amount_to_collect)
}

const looks: Record<DeliveryStatus, { tone: StatusToneName; icon: string }> = {
  assigned: { tone: 'info', icon: 'o_assignment_ind' },
  picked_up: { tone: 'attention', icon: 'o_local_shipping' },
  delivered: { tone: 'done', icon: 'o_check_circle' },
  failed: { tone: 'danger', icon: 'o_report' },
  cancelled: { tone: 'neutral', icon: 'o_block' },
  reassigned: { tone: 'neutral', icon: 'o_swap_horiz' }
}

export function deliveryLook(status: DeliveryStatus): { tone: StatusToneName; icon: string } {
  return looks[status]
}

export function canAssign(orderStatus: string): boolean {
  return orderStatus === 'packed' || orderStatus === 'delivery_failed'
}

export function deliveryMapLink(address: Pick<DeliveryAddress, 'lat' | 'lng'>): string | null {
  const lat = address.lat?.trim()
  const lng = address.lng?.trim()
  return lat && lng ? mapLink(lat, lng) : null
}

export function smsLink(phone: string, body: string): string {
  return `sms:${phone.replace(/[^\d+]/g, '')}?body=${encodeURIComponent(body)}`
}

export function deliveryWho(delivery: Pick<Delivery, 'courier' | 'courier_name'>): string | null {
  return delivery.courier?.name ?? delivery.courier_name ?? null
}

export function deliveryCourierPhone(delivery: Pick<Delivery, 'courier' | 'courier_phone'>): string | null {
  return delivery.courier_phone ?? delivery.courier?.phone ?? null
}
