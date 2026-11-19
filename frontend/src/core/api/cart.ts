import { api, type ApiClient } from './client'
import type { Availability, CatalogPhoto, LocalNames } from './catalog'
import type { ProductUnit } from './products'

export interface CartLine extends LocalNames {
  product_id: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
  price: number
  qty: string
  max_qty?: string
  line_total: number
  availability: Availability
  photo: CatalogPhoto | null
  flag: 'unavailable' | null
}

export interface CartView {
  lines: CartLine[]
  count: number
  subtotal: number
  unavailable_count: number
}

export const cartOwnerHeader = 'X-Cart-Owner'
// AI-CONTEXT: cart writes share one queue, so a hung request must time out or every later cart write waits behind it.
export const cartRequestTimeoutMs = 15000

function ownerHeaders(asCustomer: boolean): Record<string, string> {
  return asCustomer ? { [cartOwnerHeader]: 'customer' } : {}
}

export async function withCartTimeout<T>(run: (signal: AbortSignal) => Promise<T>): Promise<T> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), cartRequestTimeoutMs)
  try {
    return await run(controller.signal)
  } finally {
    clearTimeout(timer)
  }
}

export function cartApi(client: ApiClient = api) {
  return {
    get: (asCustomer = false) =>
      withCartTimeout((signal) => client.request<CartView>('/cart', { headers: ownerHeaders(asCustomer), signal })),
    setQty: (productId: string, qty: string, asCustomer = false) =>
      withCartTimeout((signal) =>
        client.request<CartView>(`/cart/items/${encodeURIComponent(productId)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json', ...ownerHeaders(asCustomer) },
          body: JSON.stringify({ qty }),
          signal
        })
      ),
    remove: (productId: string, asCustomer = false) =>
      withCartTimeout((signal) =>
        client.request<CartView>(`/cart/items/${encodeURIComponent(productId)}`, { method: 'DELETE', headers: ownerHeaders(asCustomer), signal })
      ),
    clear: (asCustomer = false) =>
      withCartTimeout((signal) => client.request<CartView>('/cart', { method: 'DELETE', headers: ownerHeaders(asCustomer), signal }))
  }
}

export type CartApi = ReturnType<typeof cartApi>
