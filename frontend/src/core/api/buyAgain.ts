import { api, type ApiClient } from './client'
import { withCartTimeout, type CartView } from './cart'
import type { LocalNames, ProductCardData } from './catalog'

export interface FrequentItem extends ProductCardData {
  last_qty: string
}

export type ReorderSkipReason = 'inactive' | 'out_of_stock' | 'limit'

export interface ReorderSkipped extends LocalNames {
  product_id: string
  reason: ReorderSkipReason
}

export interface ReorderResult {
  cart: CartView
  added: { product_id: string; qty: string }[]
  skipped: ReorderSkipped[]
}

export const frequentLimit = 10

export function buyAgainApi(client: ApiClient = api) {
  return {
    frequent: (limit = frequentLimit) => client.request<{ items: FrequentItem[] }>(`/catalog/frequent?limit=${limit}`),
    reorder: (orderId: string) =>
      withCartTimeout((signal) => client.request<ReorderResult>(`/orders/${encodeURIComponent(orderId)}/reorder`, { method: 'POST', signal }))
  }
}

export type BuyAgainApi = ReturnType<typeof buyAgainApi>
