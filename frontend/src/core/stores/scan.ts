import { defineStore } from 'pinia'
import { ApiError } from '../api/client'
import { barcodesApi, type BarcodeProduct, type BarcodesApi } from '../api/barcodes'
import { productsApi, type Product, type ProductDetail, type ProductsApi } from '../api/products'

export type ScanState = 'idle' | 'looking' | 'known' | 'unknown' | 'error'
export type ScanSearchState = 'idle' | 'loading' | 'ready' | 'error'

function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : 'unknown'
}

function summaryOf(detail: ProductDetail): BarcodeProduct {
  return {
    id: detail.id,
    name_uz: detail.name_uz,
    name_ru: detail.name_ru,
    unit: detail.unit,
    step: detail.step,
    is_weighed: detail.is_weighed,
    price: detail.price,
    active: detail.active,
    barcodes: detail.barcodes
  }
}

export const useScanStore = defineStore('scan', {
  state: () => ({
    code: '',
    state: 'idle' as ScanState,
    product: null as BarcodeProduct | null,
    errorCode: null as string | null,
    seq: 0,
    searchQuery: '',
    searchItems: [] as Product[],
    searchState: 'idle' as ScanSearchState,
    searchSeq: 0,
    attachingId: null as string | null,
    attachErrorCode: null as string | null,
    attached: false
  }),
  actions: {
    async lookup(code: string, client: BarcodesApi = barcodesApi()) {
      const trimmed = code.trim()
      if (!trimmed) return
      const seq = this.seq + 1
      this.seq = seq
      this.code = trimmed
      this.state = 'looking'
      this.product = null
      this.errorCode = null
      this.attachErrorCode = null
      this.attached = false
      this.searchQuery = ''
      this.searchItems = []
      this.searchState = 'idle'
      try {
        const found = await client.lookup(trimmed)
        if (seq !== this.seq) return
        this.product = found.product
        this.state = 'known'
      } catch (error) {
        if (seq !== this.seq) return
        const errorCode = codeOf(error)
        if (errorCode === 'barcode.not_found') {
          this.state = 'unknown'
        } else {
          this.errorCode = errorCode
          this.state = 'error'
        }
      }
    },
    retry(client?: BarcodesApi) {
      return this.lookup(this.code, client)
    },
    async search(q: string, client: ProductsApi = productsApi()) {
      const seq = this.searchSeq + 1
      this.searchSeq = seq
      this.searchQuery = q
      if (!q.trim()) {
        this.searchItems = []
        this.searchState = 'idle'
        return
      }
      this.searchState = 'loading'
      try {
        const page = await client.list({ q, categoryId: null, status: 'all', limit: 20, offset: 0 })
        if (seq !== this.searchSeq) return
        this.searchItems = page.items
        this.searchState = 'ready'
      } catch {
        if (seq !== this.searchSeq) return
        this.searchItems = []
        this.searchState = 'error'
      }
    },
    async attach(productId: string, client: ProductsApi = productsApi()) {
      if (this.attachingId || this.state !== 'unknown') return
      this.attachingId = productId
      this.attachErrorCode = null
      try {
        const detail = await client.attachBarcode(productId, this.code)
        this.product = summaryOf(detail)
        this.state = 'known'
        this.attached = true
      } catch (error) {
        this.attachErrorCode = codeOf(error)
      } finally {
        this.attachingId = null
      }
    },
    clear() {
      this.$reset()
    }
  }
})
