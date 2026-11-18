import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { AuditEntry, AuditFacets, AuditFilters } from '../api/types'
import { auditQuery, emptyAuditFilters } from '../domain/audit'

export type AuditListState = 'idle' | 'loading' | 'ready' | 'error'

function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : 'unknown'
}

function emptyFacets(): AuditFacets {
  return { actions: [], entities: [], actors: [] }
}

export const useAuditStore = defineStore('audit', {
  state: () => ({
    filters: emptyAuditFilters(),
    items: [] as AuditEntry[],
    nextCursor: null as string | null,
    state: 'idle' as AuditListState,
    loadingMore: false,
    moreErrorCode: null as string | null,
    errorCode: null as string | null,
    facets: emptyFacets(),
    facetsErrorCode: null as string | null,
    selectedId: null as string | null
  }),
  getters: {
    selected: (state): AuditEntry | null => state.items.find((item) => item.id === state.selectedId) ?? null,
    hasMore: (state): boolean => state.nextCursor !== null
  },
  actions: {
    async loadFacets(client: ApiClient = api) {
      this.facetsErrorCode = null
      try {
        this.facets = await client.auditFacets()
      } catch (error) {
        this.facets = emptyFacets()
        this.facetsErrorCode = codeOf(error)
      }
    },
    async search(client: ApiClient = api) {
      this.state = 'loading'
      this.errorCode = null
      this.moreErrorCode = null
      this.selectedId = null
      try {
        const page = await client.listAudit(auditQuery(this.filters))
        this.items = page.items
        this.nextCursor = page.next_cursor
        this.state = 'ready'
      } catch (error) {
        this.items = []
        this.nextCursor = null
        this.errorCode = codeOf(error)
        this.state = 'error'
      }
    },
    async loadMore(client: ApiClient = api) {
      if (!this.nextCursor || this.loadingMore) return
      this.loadingMore = true
      this.moreErrorCode = null
      try {
        const page = await client.listAudit(auditQuery(this.filters, this.nextCursor))
        this.items = [...this.items, ...page.items]
        this.nextCursor = page.next_cursor
      } catch (error) {
        this.moreErrorCode = codeOf(error)
      } finally {
        this.loadingMore = false
      }
    },
    setFilter<K extends keyof AuditFilters>(key: K, value: AuditFilters[K]) {
      this.filters = { ...this.filters, [key]: value === '' ? null : value }
    },
    resetFilters() {
      this.filters = emptyAuditFilters()
    },
    open(id: string) {
      this.selectedId = id
    },
    close() {
      this.selectedId = null
    }
  }
})
