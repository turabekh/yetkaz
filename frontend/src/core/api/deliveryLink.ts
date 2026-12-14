import { api, type ApiClient } from './client'
import type { ProblemReason } from './courier'
import type { PaymentMethod } from './orders'

export type LinkDeliveryStatus = 'assigned' | 'picked_up' | 'delivered' | 'failed'

export interface LinkDeliveryAddress {
  landmark: string | null
  street: string | null
  house: string | null
  lat: string | null
  lng: string | null
  phone: string | null
}

export interface LinkDelivery {
  order_number: number
  status: LinkDeliveryStatus
  provider: 'own' | 'outside'
  customer_first_name: string | null
  customer_phone: string | null
  address: LinkDeliveryAddress | null
  bag_count: number | null
  amount_to_collect: number
  payment_method: PaymentMethod
  courier_name: string | null
  store_name: string | null
  store_phone: string | null
  delivered_at: string | null
  can_act: boolean
}

const jsonHeaders = { 'Content-Type': 'application/json' }
const anonymous = { retryOnExpiry: false }

export function deliveryLinkApi(client: ApiClient = api) {
  const path = (token: string) => `/public/delivery/${encodeURIComponent(token)}`
  return {
    get: (token: string) => client.request<LinkDelivery>(path(token), undefined, anonymous),
    pickedUp: (token: string) => client.request<LinkDelivery>(`${path(token)}/picked-up`, { method: 'POST' }, anonymous),
    delivered: (token: string, cash: number | null) =>
      client.request<LinkDelivery>(`${path(token)}/delivered`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(cash === null ? {} : { cash_collected: cash }) }, anonymous),
    problem: (token: string, reason: ProblemReason, note: string | null) =>
      client.request<LinkDelivery>(`${path(token)}/problem`, { method: 'POST', headers: jsonHeaders, body: JSON.stringify(note ? { reason, note } : { reason }) }, anonymous)
  }
}

export type DeliveryLinkApi = ReturnType<typeof deliveryLinkApi>
