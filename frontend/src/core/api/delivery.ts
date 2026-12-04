import { api, type ApiClient } from './client'

export interface DeliveryZone {
  id: string
  name: string
  centre_lat: string
  centre_lng: string
  radius_km: string
  fee: number
  free_from: number | null
  active: boolean
  yandex_only?: boolean
}

export interface DeliveryZoneInput {
  name: string
  centre_lat: string
  centre_lng: string
  radius_km: string
  fee: number
  free_from: number | null
  active: boolean
  yandex_only: boolean
}

export interface DeliverableQuote {
  deliverable: true
  address_id: string
  subtotal: number
  code: null
  zone: { id: string; name: string }
  fee: number
  free_from: number | null
  free: boolean
  distance_km: string
  total: number
  requires_prepayment?: boolean | null
}

export interface OutsideQuote {
  deliverable: false
  address_id: string
  subtotal: number
  code: string
}

export type DeliveryQuote = DeliverableQuote | OutsideQuote

const jsonHeaders = { 'Content-Type': 'application/json' }

export function deliveryApi(client: ApiClient = api) {
  return {
    listZones: () => client.request<{ items: DeliveryZone[] }>('/admin/delivery-zones'),
    createZone: (input: DeliveryZoneInput) =>
      client.request<DeliveryZone>('/admin/delivery-zones', { method: 'POST', headers: jsonHeaders, body: JSON.stringify(input) }),
    updateZone: (id: string, input: DeliveryZoneInput) =>
      client.request<DeliveryZone>(`/admin/delivery-zones/${encodeURIComponent(id)}`, { method: 'PATCH', headers: jsonHeaders, body: JSON.stringify(input) }),
    removeZone: (id: string) => client.request<void>(`/admin/delivery-zones/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    quote: (addressId: string | null) =>
      client.request<DeliveryQuote>(addressId ? `/cart/delivery?address_id=${encodeURIComponent(addressId)}` : '/cart/delivery')
  }
}

export type DeliveryApi = ReturnType<typeof deliveryApi>
