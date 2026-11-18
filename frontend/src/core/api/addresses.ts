import { api, type ApiClient } from './client'

export type AddressLabel = 'home' | 'work' | 'other'

export interface Address {
  id: string
  label: AddressLabel | null
  lat: string
  lng: string
  landmark: string
  street: string | null
  house: string | null
  phone: string
  is_default: boolean
}

export interface AddressInput {
  lat: string
  lng: string
  landmark: string
  phone: string
  label: AddressLabel | null
  street: string | null
  house: string | null
}

export interface MapsConfig {
  tile_url: string
  attribution: string
  center_lat: string
  center_lng: string
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function addressesApi(client: ApiClient = api) {
  return {
    list: () => client.request<{ items: Address[] }>('/me/addresses'),
    create: (input: AddressInput) => client.request<Address>('/me/addresses', { method: 'POST', headers: jsonHeaders, body: JSON.stringify(input) }),
    update: (id: string, input: AddressInput) =>
      client.request<Address>(`/me/addresses/${encodeURIComponent(id)}`, { method: 'PATCH', headers: jsonHeaders, body: JSON.stringify(input) }),
    remove: (id: string) => client.request<void>(`/me/addresses/${encodeURIComponent(id)}`, { method: 'DELETE' }),
    setDefault: (id: string) => client.request<Address>(`/me/addresses/${encodeURIComponent(id)}/default`, { method: 'POST' }),
    maps: () => client.request<MapsConfig>('/public/maps')
  }
}

export type AddressesApi = ReturnType<typeof addressesApi>
