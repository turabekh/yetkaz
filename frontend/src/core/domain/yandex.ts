import type { StatusToneName } from './orders'

export const trackingUrlMax = 500
export const externalIdMax = 100
const feeMax = 2 ** 53 - 1

export type TrackingUrlProblem = 'required' | 'invalid' | 'length'

export function trackingUrlProblem(text: string): TrackingUrlProblem | null {
  const value = text.trim()
  if (!value) return 'required'
  if (value.length > trackingUrlMax) return 'length'
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && url.hostname ? null : 'invalid'
  } catch {
    return 'invalid'
  }
}

export function parseYandexFee(text: string): number | null | 'invalid' {
  const value = text.replace(/\s/g, '')
  if (!value) return null
  if (!/^\d+$/.test(value)) return 'invalid'
  const amount = Number(value)
  return amount <= feeMax ? amount : 'invalid'
}

export function prepaymentRequired(quote: { deliverable: boolean; requires_prepayment?: boolean | null } | null): boolean {
  return quote?.deliverable === true && 'requires_prepayment' in quote && quote.requires_prepayment === true
}

export type YandexStage = 'booking' | 'searching' | 'to_shop' | 'picked_up' | 'at_customer' | 'delivered' | 'returning' | 'cancelled' | 'failed'

const stageOf: Record<string, YandexStage> = {
  new: 'booking', estimating: 'booking', ready_for_approval: 'booking', accepted: 'booking',
  performer_lookup: 'searching', performer_draft: 'searching',
  performer_found: 'to_shop', pickup_arrived: 'to_shop', ready_for_pickup_confirmation: 'to_shop',
  pickuped: 'picked_up',
  delivery_arrived: 'at_customer', pay_waiting: 'at_customer', ready_for_delivery_confirmation: 'at_customer',
  delivered: 'delivered', delivered_finish: 'delivered',
  returning: 'returning', return_arrived: 'returning', ready_for_return_confirmation: 'returning', returned: 'returning', returned_finish: 'returning',
  cancelled: 'cancelled', cancelled_with_payment: 'cancelled', cancelled_by_taxi: 'cancelled', cancelled_with_items_on_hands: 'cancelled',
  failed: 'failed', estimating_failed: 'failed', performer_not_found: 'failed'
}

export function yandexStage(externalStatus: string | null | undefined): YandexStage | null {
  if (!externalStatus) return 'booking'
  return Object.prototype.hasOwnProperty.call(stageOf, externalStatus) ? (stageOf[externalStatus] ?? null) : null
}

const stageLooks: Record<YandexStage, { tone: StatusToneName; icon: string }> = {
  booking: { tone: 'info', icon: 'o_pending' },
  searching: { tone: 'info', icon: 'o_person_search' },
  to_shop: { tone: 'attention', icon: 'o_storefront' },
  picked_up: { tone: 'attention', icon: 'o_local_shipping' },
  at_customer: { tone: 'attention', icon: 'o_where_to_vote' },
  delivered: { tone: 'done', icon: 'o_check_circle' },
  returning: { tone: 'danger', icon: 'o_undo' },
  cancelled: { tone: 'neutral', icon: 'o_block' },
  failed: { tone: 'danger', icon: 'o_report' }
}

export function yandexStageLook(stage: YandexStage): { tone: StatusToneName; icon: string } {
  return stageLooks[stage]
}

export function etaMinutes(minutes: number | null): number | null {
  return minutes === null ? null : Math.max(1, Math.round(minutes))
}

export function distanceKm(meters: number | null): string | null {
  return meters === null ? null : (Math.round(meters / 100) / 10).toFixed(1)
}
