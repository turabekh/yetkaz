import { api, type ApiClient } from './client'

export interface ClickCallbackResult {
  error: number
  error_note: string
}

export interface ClickSimulation {
  prepare: ClickCallbackResult
  complete: ClickCallbackResult | null
}

export function clickApi(client: ApiClient = api) {
  return {
    simulate: (orderId: string) =>
      client.request<ClickSimulation>('/admin/dev/click/simulate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ order_id: orderId }) })
  }
}

export type ClickApi = ReturnType<typeof clickApi>
