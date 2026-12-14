import type { FieldErrors } from '../api/types'
import type { DeliveryQuote, DeliveryZone, DeliveryZoneInput } from '../api/delivery'

export interface ZoneDraft {
  name: string
  centre: { lat: number; lng: number } | null
  radiusKm: string
  fee: string
  freeFrom: string
  active: boolean
  yandexOnly: boolean
}

export const maxRadiusKm = 50
export const maxAmount = 1_000_000_000

export function emptyDraft(): ZoneDraft {
  return { name: '', centre: null, radiusKm: '', fee: '', freeFrom: '', active: true, yandexOnly: false }
}

export function draftOf(zone: DeliveryZone): ZoneDraft {
  return {
    name: zone.name,
    centre: { lat: Number(zone.centre_lat), lng: Number(zone.centre_lng) },
    radiusKm: String(Number(zone.radius_km)),
    fee: String(zone.fee),
    freeFrom: zone.free_from === null ? '' : String(zone.free_from),
    active: zone.active,
    yandexOnly: zone.yandex_only === true
  }
}

function amountOf(text: string): number | null {
  const clean = text.replace(/\s/g, '')
  if (!/^\d+$/.test(clean)) return null
  const value = Number(clean)
  return value <= maxAmount ? value : null
}

export function validateZone(draft: ZoneDraft): { input: DeliveryZoneInput | null; fields: FieldErrors } {
  const fields: FieldErrors = {}
  const name = draft.name.trim()
  if (name.length < 1 || name.length > 80) fields.name = 'required'
  if (!draft.centre) fields.centre = 'required'
  const radiusText = draft.radiusKm.trim().replace(',', '.')
  const radius = /^\d+(\.\d{1,2})?$/.test(radiusText) ? Number(radiusText) : NaN
  if (!(radius > 0 && radius <= maxRadiusKm)) fields.radius_km = 'invalid'
  const fee = amountOf(draft.fee)
  if (fee === null) fields.fee = 'invalid'
  const freeFrom = draft.freeFrom.trim() === '' ? null : amountOf(draft.freeFrom)
  if (draft.freeFrom.trim() !== '' && freeFrom === null) fields.free_from = 'invalid'
  if (Object.keys(fields).length > 0 || !draft.centre || fee === null) return { input: null, fields }
  return {
    input: {
      name,
      centre_lat: draft.centre.lat.toFixed(6),
      centre_lng: draft.centre.lng.toFixed(6),
      radius_km: radius.toFixed(2),
      fee,
      free_from: freeFrom,
      active: draft.active,
      yandex_only: draft.yandexOnly
    },
    fields
  }
}

export function amountToFree(quote: DeliveryQuote | null): number | null {
  if (!quote || !quote.deliverable || quote.free || quote.free_from === null || quote.free_from <= 0) return null
  const left = quote.free_from - quote.subtotal
  return left > 0 ? left : null
}

export type CheckoutStep = 'ready' | 'sign_in' | 'address' | 'zone' | 'unavailable' | 'closed' | 'wait'

export function checkoutStep(input: { guest: boolean; hasLines: boolean; unavailable: number; orderingEnabled: boolean; cartReady: boolean; delivery: { state: string; deliverable: boolean; outside: boolean } }): CheckoutStep {
  if (!input.hasLines) return 'wait'
  if (!input.orderingEnabled) return 'closed'
  if (input.unavailable > 0) return 'unavailable'
  if (input.guest) return 'sign_in'
  if (input.delivery.state === 'no_address') return 'address'
  if (input.delivery.outside) return 'zone'
  return input.cartReady && input.delivery.deliverable ? 'ready' : 'wait'
}

export function canCheckout(cartReady: boolean, delivery: { deliverable: boolean }, orderingEnabled: boolean): boolean {
  return orderingEnabled && cartReady && delivery.deliverable
}

export function withCoordinate(centre: ZoneDraft['centre'], axis: 'lat' | 'lng', text: string): ZoneDraft['centre'] {
  const value = Number(text.trim().replace(',', '.'))
  if (text.trim() === '' || !Number.isFinite(value)) return centre
  const base = centre ?? { lat: 0, lng: 0 }
  return { ...base, [axis]: value }
}
