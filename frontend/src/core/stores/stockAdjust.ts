import { defineStore } from 'pinia'
import { barcodesApi, type BarcodesApi } from '../api/barcodes'
import { productsApi, type Product, type ProductUnit, type ProductsApi } from '../api/products'
import { stockApi, type StockApi, type StockDocument, type StockDocumentResult, type StockLevel, type WriteoffReason } from '../api/stock'
import { errorCodeOf } from '../i18n/errors'
import {
  noteMaxLength,
  noteRequired,
  normalisedQty,
  qtyProblem,
  signedChange,
  type AdjustDirection,
  type StockMode
} from '../domain/stockChange'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export interface PickedProduct {
  id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
}

export interface ScannedOrListed {
  id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
}

export interface PostedResult extends StockDocumentResult {
  before: string
}

export interface StockClients {
  stock?: StockApi
  products?: ProductsApi
  barcodes?: BarcodesApi
}

export type FormProblem = 'product' | 'reason' | 'qty_invalid' | 'qty_step' | 'note_required' | 'note_too_long'

export const stockDocumentPageSize = 20

function picked(product: ScannedOrListed): PickedProduct {
  return {
    id: product.id,
    name_uz: product.name_uz,
    name_ru: product.name_ru,
    unit: product.unit,
    step: product.step,
    is_weighed: product.is_weighed
  }
}

export const useStockAdjustStore = defineStore('stockAdjust', {
  state: () => ({
    product: null as PickedProduct | null,
    level: null as StockLevel | null,
    levelState: 'idle' as LoadState,
    levelErrorCode: null as string | null,
    levelSeq: 0,
    mode: 'writeoff' as StockMode,
    reason: null as WriteoffReason | null,
    direction: 'down' as AdjustDirection,
    qty: '',
    note: '',
    confirming: false,
    submitting: false,
    result: null as PostedResult | null,
    errorCode: null as string | null,
    unknownCode: null as string | null,
    pickState: 'idle' as LoadState,
    scanning: false,
    scanQueue: [] as string[],
    searchItems: [] as Product[],
    searchState: 'idle' as LoadState,
    searchSeq: 0,
    documents: [] as StockDocument[],
    documentsState: 'idle' as LoadState,
    nextCursor: null as string | null,
    loadingMore: false,
    moreErrorCode: null as string | null
  }),
  getters: {
    problems(state): FormProblem[] {
      const problems: FormProblem[] = []
      if (!state.product) problems.push('product')
      if (state.mode === 'writeoff' && !state.reason) problems.push('reason')
      const qty = qtyProblem(state.qty, state.product?.step ?? '0.001', state.product?.is_weighed ?? false)
      if (qty) problems.push(qty)
      const note = state.note.trim()
      if (noteRequired(state.mode, state.reason) && !note) problems.push('note_required')
      if (note.length > noteMaxLength) problems.push('note_too_long')
      return problems
    },
    signedQty(): string | null {
      return this.problems.some((problem) => problem === 'qty_invalid' || problem === 'qty_step')
        ? null
        : signedChange(this.mode, this.direction, this.qty)
    }
  },
  actions: {
    choose(product: ScannedOrListed, clients: StockClients = {}) {
      if (this.submitting) return
      this.product = picked(product)
      void this.loadLevel(clients)
      this.unknownCode = null
      this.confirming = false
      this.result = null
      this.errorCode = null
    },
    async loadLevel(clients: StockClients = {}) {
      const product = this.product
      const seq = this.levelSeq + 1
      this.levelSeq = seq
      this.level = null
      this.levelErrorCode = null
      if (!product) {
        this.levelState = 'idle'
        return
      }
      this.levelState = 'loading'
      try {
        const level = await (clients.stock ?? stockApi()).level(product.id)
        if (seq !== this.levelSeq) return
        this.level = level
        this.levelState = 'ready'
      } catch (error) {
        if (seq !== this.levelSeq) return
        this.levelErrorCode = errorCodeOf(error)
        this.levelState = 'error'
      }
    },
    setMode(mode: StockMode) {
      this.mode = mode
      this.confirming = false
      this.errorCode = null
    },
    async prefill(id: string, clients: StockClients = {}) {
      this.pickState = 'loading'
      try {
        this.choose(await (clients.products ?? productsApi()).get(id), clients)
        this.pickState = 'ready'
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        this.pickState = 'error'
      }
    },
    async scanOne(code: string, clients: StockClients) {
      try {
        this.choose((await (clients.barcodes ?? barcodesApi()).lookup(code)).product, clients)
      } catch (error) {
        const lookupError = errorCodeOf(error)
        if (lookupError === 'barcode.not_found') this.unknownCode = code
        else this.errorCode = lookupError
      }
    },
    async scan(code: string, clients: StockClients = {}) {
      this.scanQueue.push(code)
      if (this.scanning) return
      this.scanning = true
      try {
        for (let next = this.scanQueue.shift(); next !== undefined; next = this.scanQueue.shift()) await this.scanOne(next, clients)
      } finally {
        this.scanning = false
      }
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
    pickFromSearch(id: string, clients: StockClients = {}) {
      const product = this.searchItems.find((item) => item.id === id)
      if (!product) return
      this.choose(product, clients)
      this.searchItems = []
      this.searchState = 'idle'
    },
    review(): boolean {
      if (this.problems.length > 0) return false
      this.errorCode = null
      this.confirming = true
      return true
    },
    async submit(clients: StockClients = {}): Promise<boolean> {
      const product = this.product
      if (!product || this.submitting || this.problems.length > 0) return false
      const before = this.level?.on_hand ?? null
      this.submitting = true
      this.errorCode = null
      const client = clients.stock ?? stockApi()
      const note = this.note.trim()
      try {
        const posted =
          this.mode === 'writeoff' && this.reason
            ? await client.writeOff({ product_id: product.id, qty: normalisedQty(this.qty), reason: this.reason, note: note || null })
            : await client.adjust({ product_id: product.id, qty: signedChange('adjust', this.direction, this.qty), note })
        this.result = { ...posted, before: before ?? posted.level.on_hand }
        this.level = posted.level
        this.levelState = 'ready'
        this.documents.unshift(posted.document)
        this.confirming = false
        this.qty = ''
        this.note = ''
        this.reason = null
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return false
      } finally {
        this.submitting = false
      }
    },
    async loadDocuments(clients: StockClients = {}) {
      this.documentsState = 'loading'
      try {
        const page = await (clients.stock ?? stockApi()).documents({ productId: null, limit: stockDocumentPageSize, cursor: null })
        this.documents = page.items
        this.nextCursor = page.next_cursor
        this.documentsState = 'ready'
      } catch {
        this.documentsState = 'error'
      }
    },
    async loadMore(clients: StockClients = {}) {
      if (this.nextCursor === null || this.loadingMore) return
      this.loadingMore = true
      this.moreErrorCode = null
      try {
        const page = await (clients.stock ?? stockApi()).documents({ productId: null, limit: stockDocumentPageSize, cursor: this.nextCursor })
        this.documents.push(...page.items)
        this.nextCursor = page.next_cursor
      } catch (error) {
        this.moreErrorCode = errorCodeOf(error)
      } finally {
        this.loadingMore = false
      }
    }
  }
})
