import { api, type ApiClient } from './client'

export interface PaymeRpcError {
  code: number
  message?: unknown
  data?: unknown
}

export interface PaymeRpcStep {
  jsonrpc?: string
  id?: unknown
  result?: Record<string, unknown>
  error?: PaymeRpcError
}

export interface PaymeSimulation {
  steps: PaymeRpcStep[]
}

export function paymeApi(client: ApiClient = api) {
  return {
    simulate: (orderId: string) =>
      client.request<PaymeSimulation>('/admin/dev/payme/simulate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ order_id: orderId }) })
  }
}

export type PaymeApi = ReturnType<typeof paymeApi>
