import { defineStore } from 'pinia'
import {
  stockOverviewApi,
  type MovementProduct,
  type StockFilter,
  type StockMovement,
  type StockOverviewApi,
  type StockRow,
  type StockSummary
} from '../api/stockOverview'
import { errorCodeOf } from '../i18n/errors'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export const stockPageSize = 50
export const movementPageSize = 50

export const useStockOverviewStore = defineStore('stockOverview', {
  state: () => ({
    filter: 'all' as StockFilter,
    q: '',
    categoryId: null as string | null,
    summary: null as StockSummary | null,
    items: [] as StockRow[],
    nextCursor: null as string | null,
    state: 'idle' as LoadState,
    errorCode: null as string | null,
    seq: 0,
    loadingMore: false,
    moreFailed: false
  }),
  actions: {
    async load(client: StockOverviewApi = stockOverviewApi()) {
      const seq = this.seq + 1
      this.seq = seq
      this.state = 'loading'
      this.errorCode = null
      this.moreFailed = false
      try {
        const page = await client.list({ filter: this.filter, q: this.q, categoryId: this.categoryId, limit: stockPageSize, cursor: null })
        if (seq !== this.seq) return
        this.summary = page.summary
        this.items = page.items
        this.nextCursor = page.next_cursor
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.seq) return
        this.items = []
        this.nextCursor = null
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    setFilter(filter: StockFilter, client?: StockOverviewApi) {
      this.filter = filter
      return this.load(client)
    },
    setSearch(q: string, client?: StockOverviewApi) {
      this.q = q
      return this.load(client)
    },
    setCategory(categoryId: string | null, client?: StockOverviewApi) {
      this.categoryId = categoryId
      return this.load(client)
    },
    async loadMore(client: StockOverviewApi = stockOverviewApi()) {
      if (this.nextCursor === null || this.loadingMore) return
      const seq = this.seq
      this.loadingMore = true
      this.moreFailed = false
      try {
        const page = await client.list({ filter: this.filter, q: this.q, categoryId: this.categoryId, limit: stockPageSize, cursor: this.nextCursor })
        if (seq !== this.seq) return
        this.items.push(...page.items)
        this.nextCursor = page.next_cursor
      } catch {
        if (seq === this.seq) this.moreFailed = true
      } finally {
        this.loadingMore = false
      }
    }
  }
})

export const useProductHistoryStore = defineStore('productHistory', {
  state: () => ({
    productId: null as string | null,
    product: null as MovementProduct | null,
    items: [] as StockMovement[],
    nextCursor: null as string | null,
    state: 'idle' as LoadState,
    errorCode: null as string | null,
    loadingMore: false,
    moreFailed: false
  }),
  actions: {
    async load(productId: string, client: StockOverviewApi = stockOverviewApi()) {
      this.productId = productId
      this.product = null
      this.items = []
      this.nextCursor = null
      this.state = 'loading'
      this.errorCode = null
      this.moreFailed = false
      try {
        const page = await client.movements(productId, movementPageSize, null)
        if (this.productId !== productId) return
        this.product = page.product
        this.items = page.items
        this.nextCursor = page.next_cursor
        this.state = 'ready'
      } catch (error) {
        if (this.productId !== productId) return
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    async loadMore(client: StockOverviewApi = stockOverviewApi()) {
      const productId = this.productId
      if (productId === null || this.nextCursor === null || this.loadingMore) return
      this.loadingMore = true
      this.moreFailed = false
      try {
        const page = await client.movements(productId, movementPageSize, this.nextCursor)
        if (this.productId !== productId) return
        this.items.push(...page.items)
        this.nextCursor = page.next_cursor
      } catch {
        this.moreFailed = true
      } finally {
        this.loadingMore = false
      }
    }
  }
})
