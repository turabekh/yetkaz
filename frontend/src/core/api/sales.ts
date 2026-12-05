import { api, type ApiClient } from './client'
import type { ProductUnit } from './products'

export const paymentMethods = ['cash', 'card'] as const
export type PaymentMethod = (typeof paymentMethods)[number]
export type SaleStatus = 'completed' | 'voided'
export type SalePaymentMethod = PaymentMethod | 'split'

export interface SalePayment {
  method: PaymentMethod
  amount: number
}

export interface StaffProduct {
  id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
  price: number
  active: boolean
  photo: { thumb_url: string } | null
}

export interface SaleLine {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  qty: string
  unit_price: number
  line_total: number
}

export interface Sale {
  id: string
  number: number
  status: SaleStatus
  payment_method: SalePaymentMethod
  payments?: SalePayment[]
  total: number
  completed_at: string
  cashier: { id: string; username: string } | null
  void_reason: string | null
  voided_at: string | null
  lines: SaleLine[]
}

export interface SaleDay {
  items: Sale[]
  totals: { cash: number; card: number; count: number }
}

export interface SaleInput {
  client_id: string
  payment_method: PaymentMethod
  lines: { product_id: string; qty: string }[]
}

const jsonHeaders = { 'Content-Type': 'application/json' }
const base = '/staff/sales'

export function salesApi(client: ApiClient = api) {
  const one = (id: string) => `${base}/${encodeURIComponent(id)}`
  return {
    complete: async (input: SaleInput): Promise<{ sale: Sale; replayed: boolean }> => {
      const { status, data } = await client.requestWithStatus<Sale>(base, { method: 'POST', body: JSON.stringify(input), headers: jsonHeaders })
      return { sale: data, replayed: status !== 201 }
    },
    today: () => client.request<SaleDay>(base),
    searchProducts: (q: string, limit = 20) =>
      client.request<{ items: StaffProduct[] }>(`/staff/products?${new URLSearchParams({ q, limit: String(limit) }).toString()}`),
    get: (id: string) => client.request<Sale>(one(id)),
    void: (id: string, reason: string) =>
      client.request<Sale>(`${one(id)}/void`, { method: 'POST', body: JSON.stringify({ reason }), headers: jsonHeaders })
  }
}

export type SalesApi = ReturnType<typeof salesApi>
