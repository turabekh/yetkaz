import { defineStore } from 'pinia'
import { aliasesApi, type AdminAlias, type AliasesApi, type AliasPatch, type AliasSource } from '../api/aliases'
import { productsApi, type ProductsApi } from '../api/products'
import { errorCodeOf } from '../i18n/errors'

export type AliasListState = 'idle' | 'loading' | 'ready' | 'error'
export type AliasSourceFilter = AliasSource | 'all'
export type AliasResultKind = 'saved' | 'promoted' | 'deleted'

export interface AliasProductRef {
  id: string
  name_uz: string
  name_ru: string
}

export interface AliasDraft {
  id: string
  text: string
  product: AliasProductRef
}

export interface AliasFilters {
  q: string
  source: AliasSourceFilter
  product: AliasProductRef | null
}

export const aliasPageSize = 50
export const aliasProductSearchLimit = 8

function emptyFilters(): AliasFilters {
  return { q: '', source: 'all', product: null }
}

function productRefOf(alias: AdminAlias): AliasProductRef {
  return { id: alias.product_id, name_uz: alias.product_name_uz, name_ru: alias.product_name_ru }
}

let listSeq = 0
const rowSeq = new Map<string, number>()

function nextRowSeq(id: string): number {
  const seq = (rowSeq.get(id) ?? 0) + 1
  rowSeq.set(id, seq)
  return seq
}

export const useAliasesStore = defineStore('aliases', {
  state: () => ({
    filters: emptyFilters(),
    page: 1,
    items: [] as AdminAlias[],
    total: 0,
    state: 'idle' as AliasListState,
    errorCode: null as string | null,
    draft: null as AliasDraft | null,
    pendingId: null as string | null,
    rowError: null as { id: string; code: string } | null,
    notice: null as string | null,
    result: null as { id: string; kind: AliasResultKind } | null
  }),
  getters: {
    pageCount: (state): number => Math.max(1, Math.ceil(state.total / aliasPageSize)),
    hasPrev: (state): boolean => state.page > 1,
    hasNext: (state): boolean => state.page < Math.max(1, Math.ceil(state.total / aliasPageSize))
  },
  actions: {
    async load(client: AliasesApi = aliasesApi()) {
      listSeq += 1
      const seq = listSeq
      this.state = 'loading'
      this.errorCode = null
      try {
        const page = await client.list({
          q: this.filters.q,
          source: this.filters.source,
          productId: this.filters.product?.id ?? null,
          page: this.page,
          limit: aliasPageSize
        })
        if (seq !== listSeq) return
        this.items = page.items
        this.total = page.total
        this.state = 'ready'
      } catch (error) {
        if (seq !== listSeq) return
        this.items = []
        this.total = 0
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    search(client: AliasesApi = aliasesApi()) {
      this.page = 1
      this.draft = null
      return this.load(client)
    },
    setQuery(q: string) {
      this.filters = { ...this.filters, q }
    },
    setSource(source: AliasSourceFilter, client: AliasesApi = aliasesApi()) {
      this.filters = { ...this.filters, source }
      return this.search(client)
    },
    setProductFilter(product: AliasProductRef | null, client: AliasesApi = aliasesApi()) {
      this.filters = { ...this.filters, product }
      return this.search(client)
    },
    resetFilters(client: AliasesApi = aliasesApi()) {
      this.filters = emptyFilters()
      return this.search(client)
    },
    goToPage(page: number, client: AliasesApi = aliasesApi()) {
      const target = Math.min(Math.max(1, page), this.pageCount)
      if (target === this.page) return Promise.resolve()
      this.page = target
      this.draft = null
      return this.load(client)
    },
    startEdit(id: string) {
      const alias = this.items.find((item) => item.id === id)
      if (!alias) return
      this.draft = { id, text: alias.text, product: productRefOf(alias) }
      this.rowError = null
      this.result = null
    },
    setDraftText(text: string) {
      if (this.draft) this.draft = { ...this.draft, text }
    },
    setDraftProduct(product: AliasProductRef) {
      if (this.draft) this.draft = { ...this.draft, product }
    },
    cancelEdit() {
      this.draft = null
      this.rowError = null
    },
    draftPatch(): AliasPatch {
      const draft = this.draft
      const alias = draft ? this.items.find((item) => item.id === draft.id) : undefined
      if (!draft || !alias) return {}
      const patch: AliasPatch = {}
      const text = draft.text.trim()
      if (text !== alias.text) patch.text = text
      if (draft.product.id !== alias.product_id) patch.product_id = draft.product.id
      return patch
    },
    async saveEdit(client: AliasesApi = aliasesApi()) {
      const draft = this.draft
      if (!draft || this.pendingId) return false
      const patch = this.draftPatch()
      if (Object.keys(patch).length === 0) {
        this.draft = null
        return true
      }
      const ok = await this.write(draft.id, patch, 'saved', client, draft.product)
      if (ok && this.draft?.id === draft.id) this.draft = null
      return ok
    },
    promote(id: string, client: AliasesApi = aliasesApi()) {
      return this.write(id, { promote: true }, 'promoted', client, null)
    },
    async write(
      id: string,
      patch: AliasPatch,
      kind: AliasResultKind,
      client: AliasesApi,
      product: AliasProductRef | null
    ): Promise<boolean> {
      if (this.pendingId) return false
      const seq = nextRowSeq(id)
      this.pendingId = id
      this.rowError = null
      this.notice = null
      this.result = null
      try {
        const saved = await client.update(id, patch)
        if (rowSeq.get(id) !== seq) return false
        this.items = this.items.map((item) => {
          if (item.id !== id) return item
          const names =
            product && product.id === saved.product_id
              ? { product_name_uz: product.name_uz, product_name_ru: product.name_ru }
              : {}
          return { ...item, ...names, text: saved.text, product_id: saved.product_id, source: saved.source, hits: saved.hits }
        })
        this.result = { id, kind }
        return true
      } catch (error) {
        if (rowSeq.get(id) !== seq) return false
        await this.fail(id, errorCodeOf(error), client)
        return false
      } finally {
        if (rowSeq.get(id) === seq && this.pendingId === id) this.pendingId = null
      }
    },
    async fail(id: string, code: string, client: AliasesApi) {
      if (code !== 'alias.not_found') {
        this.rowError = { id, code }
        return
      }
      this.items = this.items.filter((item) => item.id !== id)
      if (this.draft?.id === id) this.draft = null
      this.notice = code
      if (this.pendingId === id) this.pendingId = null
      await this.load(client)
    },
    async remove(id: string, client: AliasesApi = aliasesApi()) {
      if (this.pendingId) return false
      const seq = nextRowSeq(id)
      this.pendingId = id
      this.rowError = null
      this.notice = null
      this.result = null
      try {
        await client.remove(id)
        if (rowSeq.get(id) !== seq) return false
        this.items = this.items.filter((item) => item.id !== id)
        this.total = Math.max(0, this.total - 1)
        if (this.draft?.id === id) this.draft = null
        this.result = { id, kind: 'deleted' }
        return true
      } catch (error) {
        if (rowSeq.get(id) !== seq) return false
        await this.fail(id, errorCodeOf(error), client)
        return false
      } finally {
        if (rowSeq.get(id) === seq && this.pendingId === id) this.pendingId = null
      }
    },
    async findProducts(q: string, client: ProductsApi = productsApi()): Promise<AliasProductRef[]> {
      const trimmed = q.trim()
      if (!trimmed) return []
      const page = await client.list({ q: trimmed, categoryId: null, status: 'all', limit: aliasProductSearchLimit, offset: 0 })
      return page.items.map((item) => ({ id: item.id, name_uz: item.name_uz, name_ru: item.name_ru }))
    },
    resetForSession() {
      listSeq += 1
      rowSeq.clear()
      this.$reset()
    }
  }
})
