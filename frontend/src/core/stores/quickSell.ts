import { defineStore } from 'pinia'
import { barcodesApi, type BarcodesApi } from '../api/barcodes'
import type { ProductUnit } from '../api/products'
import { salesApi, type PaymentMethod, type Sale, type SalesApi } from '../api/sales'
import { ApiError } from '../api/errors'
import { errorCodeOf } from '../i18n/errors'
import { changeDue, lineTotal, parseReceived, qtyText } from '../domain/quickSell'
import { toMilli } from '../domain/quantity'

export interface SellableProduct {
  id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
  price: number
}

export interface CartLine {
  product: SellableProduct
  qtyMilli: number
}

export interface QuickSellClients {
  sales?: SalesApi
  barcodes?: BarcodesApi
}

type SearchState = 'idle' | 'loading' | 'ready' | 'error'

function sellableOf(product: SellableProduct): SellableProduct {
  const { id, name_uz, name_ru, unit, step, is_weighed, price } = product
  return { id, name_uz, name_ru, unit, step, is_weighed, price }
}

export function stepMilliOf(product: SellableProduct): number {
  return toMilli(product.step)
}

function defineSaleCart(id: string) {
  return defineStore(id, {
  state: () => ({
    lines: [] as CartLine[],
    payment: 'cash' as PaymentMethod,
    receivedText: '',
    clientId: null as string | null,
    scanQueue: [] as string[],
    scanning: false,
    unknownCode: null as string | null,
    errorCode: null as string | null,
    submitting: false,
    completed: null as Sale | null,
    replayNotice: false,
    focusProductId: null as string | null,
    focusSeq: 0,
    searchItems: [] as SellableProduct[],
    searchState: 'idle' as SearchState,
    searchSeq: 0
  }),
  getters: {
    total: (state): number => state.lines.reduce((sum, line) => sum + lineTotal(line.qtyMilli, line.product.price), 0),
    received: (state): number | null => parseReceived(state.receivedText),
    change(): number | null {
      return this.payment === 'cash' ? changeDue(this.received, this.total) : null
    },
    needsWeight: (state): boolean => state.lines.some((line) => line.qtyMilli <= 0),
    canComplete(): boolean {
      return this.lines.length > 0 && !this.needsWeight && !this.submitting && !this.scanning
    }
  },
  actions: {
    addProduct(product: SellableProduct) {
      this.unknownCode = null
      const existing = this.lines.find((line) => line.product.id === product.id)
      if (product.is_weighed) {
        if (!existing) this.lines.push({ product: sellableOf(product), qtyMilli: 0 })
        this.focusProductId = product.id
        this.focusSeq += 1
        return
      }
      const step = stepMilliOf(product)
      if (existing) existing.qtyMilli += step
      else this.lines.push({ product: sellableOf(product), qtyMilli: step })
    },
    setQty(productId: string, qtyMilli: number) {
      const line = this.lines.find((item) => item.product.id === productId)
      if (!line || qtyMilli <= 0) return
      line.qtyMilli = qtyMilli
    },
    setReceived(text: string) {
      this.receivedText = text.replace(/\D/g, '').slice(0, 10)
    },
    remove(productId: string) {
      this.lines = this.lines.filter((line) => line.product.id !== productId)
    },
    async scan(code: string, clients: QuickSellClients = {}) {
      if (this.completed) this.newSale()
      this.scanQueue.push(code)
      if (this.scanning) return
      this.scanning = true
      this.errorCode = null
      try {
        for (let next = this.scanQueue.shift(); next !== undefined; next = this.scanQueue.shift()) await this.scanOne(next, clients)
      } finally {
        this.scanning = false
      }
    },
    async scanOne(code: string, clients: QuickSellClients) {
      try {
        const { product } = await (clients.barcodes ?? barcodesApi()).lookup(code)
        if (!product.active) {
          this.errorCode = 'sale.product_inactive'
          return
        }
        this.addProduct(product)
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) this.unknownCode = code
        else this.errorCode = errorCodeOf(error)
      }
    },
    async search(q: string, client: SalesApi = salesApi()) {
      const seq = this.searchSeq + 1
      this.searchSeq = seq
      if (!q.trim()) {
        this.searchItems = []
        this.searchState = 'idle'
        return
      }
      this.searchState = 'loading'
      try {
        const page = await client.searchProducts(q.trim())
        if (seq !== this.searchSeq) return
        this.searchItems = page.items.map(sellableOf)
        this.searchState = 'ready'
      } catch {
        if (seq !== this.searchSeq) return
        this.searchItems = []
        this.searchState = 'error'
      }
    },
    clearSearch() {
      this.searchSeq += 1
      this.searchItems = []
      this.searchState = 'idle'
    },
    async complete(clients: QuickSellClients = {}, newId: () => string = () => crypto.randomUUID()): Promise<boolean> {
      if (!this.canComplete) return false
      this.clientId ??= newId()
      this.submitting = true
      this.errorCode = null
      try {
        const result = await (clients.sales ?? salesApi()).complete({
          client_id: this.clientId,
          payment_method: this.payment,
          lines: this.lines.map((line) => ({ product_id: line.product.id, qty: qtyText(line.qtyMilli) }))
        })
        this.completed = result.sale
        this.replayNotice = result.replayed || result.sale.total !== this.total
        if (result.sale.status === 'voided') this.clientId = null
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return false
      } finally {
        this.submitting = false
      }
    },
    newSale() {
      this.lines = []
      this.payment = 'cash'
      this.receivedText = ''
      this.clientId = null
      this.completed = null
      this.replayNotice = false
      this.focusProductId = null
      this.errorCode = null
      this.unknownCode = null
      this.clearSearch()
    }
  }
})
}

export const useQuickSellStore = defineSaleCart('quickSell')
export const usePosCartStore = defineSaleCart('posCart')
export type SaleCartStore = ReturnType<typeof useQuickSellStore>
