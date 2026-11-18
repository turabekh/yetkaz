import { defineStore } from 'pinia'
import { barcodesApi, type BarcodesApi } from '../api/barcodes'
import {
  stocktakesApi,
  type StartInput,
  type StocktakeListItem,
  type StocktakeLine,
  type StocktakeReview,
  type StocktakesApi
} from '../api/stocktakes'
import { ApiError } from '../api/errors'
import { errorCodeOf } from '../i18n/errors'
import { countProblem, countRule, filterLines, parseCounted, summarize, type LineFilter } from '../domain/stocktake'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export const useStocktakesStore = defineStore('stocktakes', {
  state: () => ({
    items: [] as StocktakeListItem[],
    state: 'idle' as LoadState,
    nextCursor: null as string | null,
    loadingMore: false,
    moreFailed: false,
    starting: false,
    errorCode: null as string | null
  }),
  actions: {
    async load(client: StocktakesApi = stocktakesApi()) {
      this.state = 'loading'
      try {
        const page = await client.list()
        this.items = page.items
        this.nextCursor = page.next_cursor
        this.state = 'ready'
      } catch {
        this.state = 'error'
      }
    },
    async loadMore(client: StocktakesApi = stocktakesApi()) {
      const cursor = this.nextCursor
      if (cursor === null || this.loadingMore) return
      this.loadingMore = true
      this.moreFailed = false
      try {
        const page = await client.list(cursor)
        const known = new Set(this.items.map((item) => item.id))
        this.items.push(...page.items.filter((item) => !known.has(item.id)))
        this.nextCursor = page.next_cursor
      } catch {
        this.moreFailed = true
      } finally {
        this.loadingMore = false
      }
    },
    async start(input: StartInput, client: StocktakesApi = stocktakesApi()): Promise<string | null> {
      if (this.starting) return null
      if (input.scope === 'category' && !input.category_id) {
        this.errorCode = 'stocktake.scope_invalid'
        return null
      }
      this.starting = true
      this.errorCode = null
      try {
        return (await client.start(input)).stocktake.id
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return null
      } finally {
        this.starting = false
      }
    }
  }
})

export interface CountClients {
  stocktakes?: StocktakesApi
  barcodes?: BarcodesApi
}

export const useStocktakeStore = defineStore('stocktake', {
  state: () => ({
    review: null as StocktakeReview | null,
    state: 'idle' as LoadState,
    busy: false,
    scanning: false,
    scanQueue: [] as string[],
    errorCode: null as string | null,
    unknownCode: null as string | null,
    weighProductId: null as string | null,
    lastScannedId: null as string | null,
    filter: 'uncounted' as LineFilter,
    query: '',
    posted: false,
    negativeIds: [] as string[],
    scanClients: {} as CountClients
  }),
  getters: {
    isCounting: (state) => state.review?.stocktake.status === 'counting',
    working: (state) => state.busy || state.scanning,
    lines: (state): StocktakeLine[] => state.review?.lines ?? [],
    summary(): ReturnType<typeof summarize> {
      return summarize(this.lines)
    },
    visibleLines(): StocktakeLine[] {
      return filterLines(this.lines, this.filter, this.query)
    },
    weighLine(): StocktakeLine | null {
      return this.lines.find((line) => line.product_id === this.weighProductId) ?? null
    }
  },
  actions: {
    async load(id: string, client: StocktakesApi = stocktakesApi()) {
      this.state = 'loading'
      this.errorCode = null
      try {
        this.review = await client.get(id)
        this.state = 'ready'
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    replaceLine(line: StocktakeLine) {
      const lines = this.review?.lines
      if (!lines) return
      const index = lines.findIndex((item) => item.product_id === line.product_id)
      if (index >= 0) lines.splice(index, 1, line)
    },
    inScope(productId: string): boolean {
      return this.lines.some((line) => line.product_id === productId)
    },
    async mutate(call: (client: StocktakesApi, id: string) => Promise<StocktakeLine>, client: StocktakesApi): Promise<boolean> {
      const id = this.review?.stocktake.id
      if (!id) return false
      this.errorCode = null
      try {
        this.replaceLine(await call(client, id))
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        return false
      }
    },
    async scanOne(code: string, clients: CountClients) {
      try {
        const { product } = await (clients.barcodes ?? barcodesApi()).lookup(code)
        if (!this.inScope(product.id)) {
          this.errorCode = 'stocktake.product_out_of_scope'
          return
        }
        this.lastScannedId = product.id
        if (product.is_weighed) {
          this.weighProductId = product.id
          return
        }
        await this.mutate((client, id) => client.add(id, product.id, product.step), clients.stocktakes ?? stocktakesApi())
      } catch (error) {
        const failure = errorCodeOf(error)
        if (failure === 'barcode.not_found') this.unknownCode = code
        else this.errorCode = failure
      }
    },
    async scan(code: string, clients: CountClients = {}) {
      if (!this.isCounting) return
      this.scanQueue.push(code)
      this.scanClients = clients
      if (this.scanning || this.weighProductId) return
      this.unknownCode = null
      this.errorCode = null
      await this.drainScans()
    },
    async drainScans() {
      if (this.scanning) return
      this.scanning = true
      try {
        while (!this.weighProductId) {
          const next = this.scanQueue.shift()
          if (next === undefined) break
          await this.scanOne(next, this.scanClients)
        }
      } finally {
        this.scanning = false
      }
    },
    async addWeight(text: string, client: StocktakesApi = stocktakesApi()): Promise<boolean> {
      const productId = this.weighProductId
      if (!productId || this.busy) return false
      const delta = parseCounted(text, false)
      if (delta === null) {
        this.errorCode = 'stocktake.qty_invalid'
        return false
      }
      this.busy = true
      let ok: boolean
      try {
        ok = await this.mutate((api, id) => api.add(id, productId, delta), client)
        if (ok) this.weighProductId = null
      } finally {
        this.busy = false
      }
      if (ok) await this.drainScans()
      return ok
    },
    async closeWeigh() {
      this.weighProductId = null
      await this.drainScans()
    },
    async setCounted(productId: string, text: string, client: StocktakesApi = stocktakesApi()): Promise<boolean> {
      if (!this.isCounting || this.busy) return false
      const line = this.lines.find((item) => item.product_id === productId)
      const problem = line ? countProblem(text, countRule(line)) : 'stocktake.qty_invalid'
      const counted = parseCounted(text)
      if (problem !== null || counted === null) {
        this.errorCode = problem ?? 'stocktake.qty_invalid'
        return false
      }
      this.busy = true
      try {
        return await this.mutate((api, id) => api.setCounted(id, productId, counted), client)
      } finally {
        this.busy = false
      }
    },
    async post(client: StocktakesApi = stocktakesApi()): Promise<boolean> {
      const id = this.review?.stocktake.id
      if (!id || this.working) return false
      this.busy = true
      this.errorCode = null
      this.negativeIds = []
      try {
        this.review = await client.post(id)
        this.posted = true
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        if (this.errorCode === 'stocktake.negative_result' && error instanceof ApiError) this.negativeIds = Object.keys(error.fields ?? {})
        return false
      } finally {
        this.busy = false
      }
    },
    async cancel(client: StocktakesApi = stocktakesApi()): Promise<boolean> {
      const review = this.review
      if (!review || this.working) return false
      this.busy = true
      this.errorCode = null
      try {
        const stocktake = await client.cancel(review.stocktake.id)
        this.review = { ...review, stocktake }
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
