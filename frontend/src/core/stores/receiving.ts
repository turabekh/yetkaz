import { defineStore } from 'pinia'
import { barcodesApi, type BarcodesApi } from '../api/barcodes'
import { productsApi, type Product, type ProductsApi } from '../api/products'
import {
  receivingApi,
  type Receipt,
  type ReceiptDetail,
  type ReceiptStatus,
  type ReceivingApi,
  type Supplier,
  type SupplierInput
} from '../api/receiving'
import { errorCodeOf } from '../i18n/errors'
import { milliToText, toMilli } from '../domain/quantity'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export interface LineProduct {
  id: string
  name_uz: string
  name_ru: string
  unit: Product['unit']
  step: string
  last_cost: number | null
  track_expiry: boolean
}

export function addQty(qty: string, step: string): string {
  return milliToText(toMilli(qty) + toMilli(step))
}

function lineProductOf(product: Product): LineProduct {
  return {
    id: product.id,
    name_uz: product.name_uz,
    name_ru: product.name_ru,
    unit: product.unit,
    step: product.step,
    last_cost: product.last_cost,
    track_expiry: product.track_expiry
  }
}

export const useSuppliersStore = defineStore('suppliers', {
  state: () => ({
    items: [] as Supplier[],
    state: 'idle' as LoadState,
    q: '',
    saving: false,
    errorCode: null as string | null
  }),
  getters: {
    nameOf: (state) => (id: string | null) => state.items.find((item) => item.id === id)?.name ?? null
  },
  actions: {
    async load(q?: string, client: ReceivingApi = receivingApi()) {
      if (q !== undefined) this.q = q
      this.state = 'loading'
      try {
        this.items = (await client.listSuppliers(this.q)).items
        this.state = 'ready'
      } catch {
        this.state = 'error'
      }
    },
    async save(id: string | null, input: SupplierInput, client: ReceivingApi = receivingApi()): Promise<boolean> {
      if (this.saving) return false
      this.saving = true
      this.errorCode = null
      try {
        const saved = id ? await client.updateSupplier(id, input) : await client.createSupplier(input)
        const index = this.items.findIndex((item) => item.id === saved.id)
        if (index >= 0) this.items.splice(index, 1, saved)
        else this.items.unshift(saved)
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return false
      } finally {
        this.saving = false
      }
    },
    async setActive(id: string, active: boolean, client: ReceivingApi = receivingApi()) {
      this.errorCode = null
      try {
        const saved = await client.updateSupplier(id, { active })
        const index = this.items.findIndex((item) => item.id === id)
        if (index >= 0) this.items.splice(index, 1, saved)
      } catch (error) {
        this.errorCode = errorCodeOf(error)
      }
    }
  }
})

export const receiptPageSize = 50

export const useReceiptsStore = defineStore('receipts', {
  state: () => ({
    items: [] as Receipt[],
    state: 'idle' as LoadState,
    status: null as ReceiptStatus | null,
    supplierId: null as string | null,
    nextCursor: null as string | null,
    loadingMore: false,
    creating: false,
    errorCode: null as string | null
  }),
  actions: {
    async load(client: ReceivingApi = receivingApi()) {
      this.state = 'loading'
      try {
        const page = await client.listReceipts({ status: this.status, supplierId: this.supplierId, limit: receiptPageSize, cursor: null })
        this.items = page.items
        this.nextCursor = page.next_cursor
        this.state = 'ready'
      } catch {
        this.state = 'error'
      }
    },
    async loadMore(client: ReceivingApi = receivingApi()) {
      if (this.nextCursor === null || this.loadingMore) return
      this.loadingMore = true
      try {
        const page = await client.listReceipts({ status: this.status, supplierId: this.supplierId, limit: receiptPageSize, cursor: this.nextCursor })
        this.items.push(...page.items)
        this.nextCursor = page.next_cursor
      } catch (error) {
        this.errorCode = errorCodeOf(error)
      } finally {
        this.loadingMore = false
      }
    },
    setFilters(status: ReceiptStatus | null, supplierId: string | null, client?: ReceivingApi) {
      this.status = status
      this.supplierId = supplierId
      return this.load(client)
    },
    async create(client: ReceivingApi = receivingApi()): Promise<string | null> {
      if (this.creating) return null
      this.creating = true
      this.errorCode = null
      try {
        return (await client.createReceipt(null)).id
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return null
      } finally {
        this.creating = false
      }
    }
  }
})

export interface ReceiptClients {
  receiving?: ReceivingApi
  products?: ProductsApi
  barcodes?: BarcodesApi
}

export const useReceiptStore = defineStore('receipt', {
  state: () => ({
    receipt: null as ReceiptDetail | null,
    products: {} as Record<string, LineProduct>,
    state: 'idle' as LoadState,
    busy: false,
    scanning: false,
    scanQueue: [] as string[],
    errorCode: null as string | null,
    unknownCode: null as string | null,
    searchItems: [] as Product[],
    searchState: 'idle' as LoadState,
    searchSeq: 0
  }),
  getters: {
    isDraft: (state) => state.receipt?.status === 'draft',
    working: (state) => state.busy || state.scanning
  },
  actions: {
    async load(id: string, clients: ReceiptClients = {}) {
      this.state = 'loading'
      this.errorCode = null
      this.unknownCode = null
      try {
        this.receipt = await (clients.receiving ?? receivingApi()).getReceipt(id)
        await this.fetchProducts(clients)
        this.state = 'ready'
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    async fetchProducts(clients: ReceiptClients) {
      const missing = [...new Set((this.receipt?.lines ?? []).map((line) => line.product_id))].filter((id) => !this.products[id])
      const products = clients.products ?? productsApi()
      const found = await Promise.all(missing.map((id) => products.get(id)))
      for (const product of found) this.products[product.id] = lineProductOf(product)
    },
    run(action: (client: ReceivingApi) => Promise<ReceiptDetail>, clients: ReceiptClients): Promise<boolean> {
      if (this.busy || this.scanning) return Promise.resolve(false)
      return this.apply(action, clients)
    },
    lineActionFor(product: Product): ((client: ReceivingApi) => Promise<ReceiptDetail>) | null {
      const receipt = this.receipt
      if (!receipt) return null
      this.products[product.id] = lineProductOf(product)
      const existing = receipt.lines.find((line) => line.product_id === product.id)
      if (existing) return (client) => client.updateLine(receipt.id, existing.id, { qty: addQty(existing.qty, product.step) })
      return (client) => client.addLine(receipt.id, { product_id: product.id, qty: product.step, unit_cost: product.last_cost ?? 0, expiry_date: null })
    },
    async scanOne(code: string, clients: ReceiptClients) {
      try {
        const found = await (clients.barcodes ?? barcodesApi()).lookup(code)
        const product = await (clients.products ?? productsApi()).get(found.product.id)
        const action = this.lineActionFor(product)
        if (action) await this.apply(action, clients)
      } catch (error) {
        const errorCode = errorCodeOf(error)
        if (errorCode === 'barcode.not_found') this.unknownCode = code
        else this.errorCode = errorCode
      }
    },
    async scan(code: string, clients: ReceiptClients = {}) {
      if (!this.receipt) return
      this.scanQueue.push(code)
      if (this.scanning) return
      this.scanning = true
      this.unknownCode = null
      this.errorCode = null
      try {
        for (let next = this.scanQueue.shift(); next !== undefined; next = this.scanQueue.shift()) await this.scanOne(next, clients)
      } finally {
        this.scanning = false
      }
    },
    async apply(action: (client: ReceivingApi) => Promise<ReceiptDetail>, clients: ReceiptClients): Promise<boolean> {
      this.busy = true
      this.errorCode = null
      try {
        this.receipt = await action(clients.receiving ?? receivingApi())
        await this.fetchProducts(clients)
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return false
      } finally {
        this.busy = false
      }
    },
    async addProduct(product: Product, clients: ReceiptClients = {}) {
      if (this.busy || this.scanning) return false
      const action = this.lineActionFor(product)
      if (!action) return false
      this.unknownCode = null
      return this.run(action, clients)
    },
    async search(q: string, client: ProductsApi = productsApi()) {
      const seq = this.searchSeq + 1
      this.searchSeq = seq
      if (!q.trim()) {
        this.searchItems = []
        this.searchState = 'idle'
        return
      }
      this.searchState = 'loading'
      try {
        const page = await client.list({ q, categoryId: null, status: 'active', limit: 20, offset: 0 })
        if (seq !== this.searchSeq) return
        this.searchItems = page.items
        this.searchState = 'ready'
      } catch {
        if (seq !== this.searchSeq) return
        this.searchItems = []
        this.searchState = 'error'
      }
    },
    updateLine(lineId: string, patch: { qty?: string; unit_cost?: number; expiry_date?: string | null }, clients: ReceiptClients = {}) {
      const id = this.receipt?.id
      if (!id) return Promise.resolve(false)
      return this.run((client) => client.updateLine(id, lineId, patch), clients)
    },
    removeLine(lineId: string, clients: ReceiptClients = {}) {
      const id = this.receipt?.id
      if (!id) return Promise.resolve(false)
      return this.run((client) => client.removeLine(id, lineId), clients)
    },
    setSupplier(supplierId: string | null, clients: ReceiptClients = {}) {
      const id = this.receipt?.id
      if (!id) return Promise.resolve(false)
      return this.run((client) => client.updateReceipt(id, { supplier_id: supplierId }), clients)
    },
    post(clients: ReceiptClients = {}) {
      const id = this.receipt?.id
      if (!id) return Promise.resolve(false)
      return this.run((client) => client.post(id), clients)
    },
    async reverse(reason: string, clients: ReceiptClients = {}): Promise<string | null> {
      const id = this.receipt?.id
      if (!id || this.busy || this.scanning) return null
      if (!reason.trim()) {
        this.errorCode = 'receipt.reason_invalid'
        return null
      }
      this.busy = true
      this.errorCode = null
      try {
        return (await (clients.receiving ?? receivingApi()).reverse(id, reason.trim())).id
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return null
      } finally {
        this.busy = false
      }
    },
    async remove(clients: ReceiptClients = {}): Promise<boolean> {
      const id = this.receipt?.id
      if (!id || this.busy || this.scanning) return false
      this.busy = true
      this.errorCode = null
      try {
        await (clients.receiving ?? receivingApi()).deleteReceipt(id)
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return false
      } finally {
        this.busy = false
      }
    }
  }
})

export function signedTotal(receipt: Pick<Receipt, 'total' | 'reverses_id'>): number {
  return receipt.reverses_id ? -receipt.total : receipt.total
}

export function parseUnitCost(text: string): number | null {
  const trimmed = text.trim()
  if (!/^\d+$/.test(trimmed)) return null
  const value = Number(trimmed)
  return Number.isSafeInteger(value) ? value : null
}
