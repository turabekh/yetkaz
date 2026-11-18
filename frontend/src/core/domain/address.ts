import type { Address, AddressInput, AddressLabel } from '../api/addresses'
import { canonicalPhone, isCompleteNational } from './phone'

export interface Pin {
  lat: number
  lng: number
}

export type { AddressLabel }
export const addressLabels: readonly AddressLabel[] = ['home', 'work', 'other']

export interface AddressDraft {
  pin: Pin | null
  landmark: string
  phone: string
  street: string
  house: string
  label: AddressLabel | null
}

export type AddressField = 'pin' | 'landmark' | 'phone'
export type AddressFormErrors = Partial<Record<AddressField, string>>

export const landmarkMin = 2
export const landmarkMax = 200

export function cleanText(value: string): string {
  return value.trim().replace(/\s+/g, ' ')
}

export function validateAddress(draft: AddressDraft): AddressFormErrors {
  const errors: AddressFormErrors = {}
  if (!draft.pin) errors.pin = 'address.pin_required'
  const landmark = cleanText(draft.landmark)
  if (landmark.length < landmarkMin || landmark.length > landmarkMax) errors.landmark = 'address.landmark_invalid'
  if (!isCompleteNational(draft.phone)) errors.phone = 'account.phone_invalid'
  return errors
}

export function pinOf(address: Pick<Address, 'lat' | 'lng'>): Pin | null {
  const lat = Number(address.lat)
  const lng = Number(address.lng)
  return Number.isFinite(lat) && Number.isFinite(lng) ? { lat, lng } : null
}

export function toInput(draft: AddressDraft): AddressInput | null {
  if (!draft.pin) return null
  const optional = (value: string) => cleanText(value) || null
  return {
    lat: draft.pin.lat.toFixed(6),
    lng: draft.pin.lng.toFixed(6),
    landmark: cleanText(draft.landmark),
    phone: canonicalPhone(draft.phone),
    label: draft.label,
    street: optional(draft.street),
    house: optional(draft.house)
  }
}

export function labelOf(value: string | null): AddressLabel | null {
  return addressLabels.find((label) => label === value) ?? null
}

export function defaultFirst(items: readonly Address[]): Address[] {
  return [...items].sort((a, b) => Number(b.is_default) - Number(a.is_default))
}

export type GeoErrorCode = 'address.geo_denied' | 'address.geo_unavailable'

export interface GeoSource {
  getCurrentPosition: (success: (position: { coords: { latitude: number; longitude: number } }) => void, failure: (error: { code: number }) => void, options?: { enableHighAccuracy?: boolean; timeout?: number }) => void
}

export const geoPermissionDenied = 1

export function locate(source: GeoSource | null | undefined): Promise<Pin> {
  return new Promise((resolve, reject) => {
    if (!source) {
      reject(new Error('address.geo_unavailable'))
      return
    }
    source.getCurrentPosition(
      (position) => resolve({ lat: position.coords.latitude, lng: position.coords.longitude }),
      (error) => reject(new Error(error.code === geoPermissionDenied ? 'address.geo_denied' : 'address.geo_unavailable')),
      { enableHighAccuracy: true, timeout: 15000 }
    )
  })
}

const htmlEscapes: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }

export function plainTextHtml(value: string): string {
  return value.replace(/[&<>"']/g, (char) => htmlEscapes[char] ?? char)
}
