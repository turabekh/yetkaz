import { defineStore } from 'pinia'
import { catalogApi, type CatalogApi, type ProductCardData } from '../api/catalog'
import { errorCodeOf } from '../i18n/errors'
import { browserStorage, type KeyValueStorage } from '../storage'
import { addRecent, isSearchable, readRecent, writeRecent } from '../domain/recentSearches'

export type SearchState = 'idle' | 'short' | 'loading' | 'ready' | 'error'

export const searchDebounceMs = 250

let sequence = 0
let timer: ReturnType<typeof setTimeout> | null = null

function apiClient(): CatalogApi {
  return catalogApi()
}

function storage(): KeyValueStorage {
  return browserStorage()
}

function cancelTimer() {
  if (timer !== null) clearTimeout(timer)
  timer = null
}

export const useCustomerSearchStore = defineStore('customerSearch', {
  state: () => ({
    query: '',
    settled: '',
    items: [] as ProductCardData[],
    state: 'idle' as SearchState,
    errorCode: null as string | null,
    recent: readRecent(storage())
  }),
  actions: {
    schedule(text: string) {
      cancelTimer()
      sequence++
      this.query = text
      const searchable = isSearchable(text)
      if (searchable) {
        this.state = 'loading'
        this.errorCode = null
      } else {
        this.reset(text)
      }
      timer = setTimeout(() => {
        timer = null
        this.settled = text
        if (searchable) void this.run(text)
      }, searchDebounceMs)
    },
    async searchNow(text: string, remember = false) {
      cancelTimer()
      this.query = text
      this.settled = text
      if (remember) this.remember(text)
      if (!isSearchable(text)) {
        this.reset(text)
        return
      }
      await this.run(text)
    },
    rememberShown() {
      if (this.state === 'ready' && this.items.length > 0) this.remember(this.query)
    },
    reset(text: string) {
      sequence++
      this.items = []
      this.errorCode = null
      this.state = text.trim() ? 'short' : 'idle'
    },
    async run(text: string) {
      const token = ++sequence
      this.state = 'loading'
      this.errorCode = null
      try {
        const page = await apiClient().search(text.trim())
        if (token !== sequence) return
        this.items = page.items
        this.state = 'ready'
      } catch (error) {
        if (token !== sequence) return
        this.items = []
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    remember(text: string) {
      if (!text.trim()) return
      this.recent = addRecent(this.recent, text)
      writeRecent(storage(), this.recent)
    },
    clearRecent() {
      this.recent = []
      writeRecent(storage(), [])
    },
    cancel() {
      cancelTimer()
      sequence++
    }
  }
})
