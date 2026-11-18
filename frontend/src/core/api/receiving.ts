import { api, type ApiClient } from './client'

export interface Supplier {
  id: string
  name: string
  phone: string | null
  note: string | null
  active: boolean
}

export interface SupplierInput {
  name: string
  phone: string | null
  note: string | null
}

export type SupplierPatch = Partial<SupplierInput> & { active?: boolean }

export const receiptStatuses = ['draft', 'posted', 'reversed'] as const
export type ReceiptStatus = (typeof receiptStatuses)[number]

export interface Receipt {
  id: string
  number: number
  status: ReceiptStatus
  supplier_id: string | null
  note: string | null
  posted_at: string | null
  posted_by: string | null
  reverses_id: string | null
  reversed_by_id: string | null
  created_by: string | null
  created_at: string
  total: number
  line_count: number
}

export interface ReceiptLine {
  id: string
  product_id: string
  qty: string
  unit_cost: number
  expiry_date: string | null
  total: number
}

export interface ReceiptDetail extends Receipt {
  lines: ReceiptLine[]
}

export interface ReceiptPage {
  items: Receipt[]
  next_cursor: string | null
}

export interface ReceiptQuery {
  status: ReceiptStatus | null
  supplierId: string | null
  limit: number
  cursor: string | null
}

export interface LineInput {
  product_id: string
  qty: string
  unit_cost: number
  expiry_date: string | null
}

export type LinePatch = Partial<Omit<LineInput, 'product_id'>>

const jsonHeaders = { 'Content-Type': 'application/json' }

export function receiptQueryString(query: ReceiptQuery): string {
  const params = new URLSearchParams()
  if (query.status) params.set('status', query.status)
  if (query.supplierId) params.set('supplier_id', query.supplierId)
  params.set('limit', String(query.limit))
  if (query.cursor !== null) params.set('cursor', query.cursor)
  return params.toString()
}

export function receivingApi(client: ApiClient = api) {
  const suppliers = '/admin/suppliers'
  const receipts = '/admin/receipts'
  const receipt = (id: string) => `${receipts}/${encodeURIComponent(id)}`
  const send = <T>(path: string, method: string, body?: unknown) =>
    client.request<T>(path, body === undefined ? { method } : { method, body: JSON.stringify(body), headers: jsonHeaders })
  return {
    listSuppliers: (q = '') => {
      const params = new URLSearchParams()
      if (q.trim()) params.set('q', q.trim())
      const query = params.toString()
      return client.request<{ items: Supplier[] }>(query ? `${suppliers}?${query}` : suppliers)
    },
    createSupplier: (input: SupplierInput) => send<Supplier>(suppliers, 'POST', input),
    updateSupplier: (id: string, patch: SupplierPatch) => send<Supplier>(`${suppliers}/${encodeURIComponent(id)}`, 'PATCH', patch),
    listReceipts: (query: ReceiptQuery) => client.request<ReceiptPage>(`${receipts}?${receiptQueryString(query)}`),
    createReceipt: (supplierId: string | null) => send<ReceiptDetail>(receipts, 'POST', { supplier_id: supplierId }),
    getReceipt: (id: string) => client.request<ReceiptDetail>(receipt(id)),
    updateReceipt: (id: string, patch: { supplier_id?: string | null; note?: string | null }) => send<ReceiptDetail>(receipt(id), 'PATCH', patch),
    deleteReceipt: (id: string) => send<null>(receipt(id), 'DELETE'),
    addLine: (id: string, line: LineInput) => send<ReceiptDetail>(`${receipt(id)}/lines`, 'POST', line),
    updateLine: (id: string, lineId: string, patch: LinePatch) =>
      send<ReceiptDetail>(`${receipt(id)}/lines/${encodeURIComponent(lineId)}`, 'PATCH', patch),
    removeLine: (id: string, lineId: string) => send<ReceiptDetail>(`${receipt(id)}/lines/${encodeURIComponent(lineId)}`, 'DELETE'),
    post: (id: string) => send<ReceiptDetail>(`${receipt(id)}/post`, 'POST'),
    reverse: (id: string, reason: string) => send<ReceiptDetail>(`${receipt(id)}/reverse`, 'POST', { reason })
  }
}

export type ReceivingApi = ReturnType<typeof receivingApi>
