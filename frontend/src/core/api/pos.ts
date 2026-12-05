import { api, type ApiClient } from './client'
import type { PaymentMethod, Sale } from './sales'

export type PosPaymentMode = PaymentMethod | 'split'

export interface Shift {
  id: string
  cashier_id: string
  status: 'open' | 'closed'
  opened_at: string
  opening_cash: number
  closed_at: string | null
  closed_by: string | null
  closing_cash: number | null
  expected_cash: number | null
  difference: number | null
  note: string | null
}

export interface PosPayment {
  method: PaymentMethod
  amount: number
}

export interface PosSale extends Omit<Sale, 'payment_method'> {
  payment_method: PosPaymentMode
  payments: PosPayment[]
  cash_tendered: number | null
  change: number | null
  shift_id: string | null
}

export interface PosSaleInput {
  client_id: string
  lines: { product_id: string; qty: string }[]
  payments: PosPayment[]
  cash_tendered?: number
}

export interface PosCashier {
  id: string | null
  username: string | null
}

export interface ReturnableLine {
  id: string
  product_id: string
  name_uz: string
  name_ru: string
  unit: string
  qty: string
  returned_qty: string
  unit_price: number
  line_total: number
}

export interface ReturnableSale {
  id: string
  number: number
  status: string
  total: number
  completed_at: string
  cashier: PosCashier
  payment_method: string
  payments: PosPayment[]
  lines: ReturnableLine[]
}

export type RefundMethod = 'cash' | 'card'

export interface ReturnInput {
  client_id: string
  sale_id: string
  refund_method: RefundMethod
  reason: string
  lines: { sale_line_id: string; qty: string }[]
}

export interface PosReturn {
  id: string
  number: number
  sale_id: string
  sale_number: number
  shift_id: string
  cashier: PosCashier
  refund_method: RefundMethod
  total: number
  reason: string
  created_at: string
}

export interface ShiftReport {
  shift: Shift
  cashier_username: string | null
  opening_cash: number
  cash_sales: number
  card_sales: number
  cash_refunds: number
  card_refunds: number
  expected_cash: number
  closing_cash: number | null
  difference: number | null
  sales_count: number
  returns_count: number
  voided_count: number
}

export type ReceiptKind = 'sale' | 'return'

export interface ReceiptLine {
  name_uz: string
  name_ru: string
  unit: string
  qty: string
  unit_price: number
  line_total: number
}

export interface Receipt {
  kind: ReceiptKind
  id: string
  number: number
  sale_number: number | null
  status: string
  at: string
  cashier: string | null
  store_name: string
  header: string
  footer: string
  lines: ReceiptLine[]
  total: number
  payments: PosPayment[]
  cash_tendered: number | null
  change: number | null
}

export interface ShiftListQuery {
  day?: string | undefined
  cashierId?: string | undefined
}

const jsonHeaders = { 'Content-Type': 'application/json' }
const base = '/staff/pos'

export function posApi(client: ApiClient = api) {
  const post = <T>(path: string, body: unknown) => client.request<T>(`${base}${path}`, { method: 'POST', body: JSON.stringify(body), headers: jsonHeaders })
  return {
    currentShift: async (): Promise<Shift | null> => (await client.request<{ shift: Shift | null }>(`${base}/shifts/current`)).shift,
    openShift: (openingCash: number) => post<Shift>('/shifts/open', { opening_cash: openingCash }),
    closeShift: (id: string, closingCash: number, note: string | null) =>
      post<Shift>(`/shifts/${encodeURIComponent(id)}/close`, { closing_cash: closingCash, note }),
    completeSale: async (input: PosSaleInput): Promise<{ sale: PosSale; replayed: boolean }> => {
      const { status, data } = await client.requestWithStatus<PosSale>(`${base}/sales`, { method: 'POST', body: JSON.stringify(input), headers: jsonHeaders })
      return { sale: data, replayed: status !== 201 }
    },
    saleByNumber: (n: number) => client.request<ReturnableSale>(`${base}/sales/by-number/${encodeURIComponent(String(n))}`),
    createReturn: (input: ReturnInput) => post<PosReturn>('/returns', input),
    listShifts: async (query: ShiftListQuery = {}): Promise<ShiftReport[]> => {
      const params = new URLSearchParams()
      if (query.day) params.set('day', query.day)
      if (query.cashierId) params.set('cashier_id', query.cashierId)
      const qs = params.toString()
      return (await client.request<{ items: ShiftReport[] }>(`${base}/shifts${qs ? `?${qs}` : ''}`)).items
    },
    shiftReport: (id: string) => client.request<ShiftReport>(`${base}/shifts/${encodeURIComponent(id)}/report`),
    receipt: (kind: ReceiptKind, id: string) => client.request<Receipt>(`${base}/receipts/${kind}/${encodeURIComponent(id)}`)
  }
}

export type PosApi = ReturnType<typeof posApi>
