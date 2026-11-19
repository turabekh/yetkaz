import { defineStore } from 'pinia'
import { salesApi, type SalesApi, type StaffProduct } from '../api/sales'

export const useSubstituteSearchStore = defineStore('substituteSearch', {
  state: () => ({
    query: '',
    items: [] as StaffProduct[],
    state: 'idle' as 'idle' | 'loading' | 'ready' | 'error',
    seq: 0
  }),
  actions: {
    async search(query: string, excludeIds: readonly string[], client: SalesApi = salesApi()) {
      this.query = query
      const trimmed = query.trim()
      this.seq += 1
      const seq = this.seq
      if (!trimmed) {
        this.items = []
        this.state = 'idle'
        return
      }
      this.state = 'loading'
      try {
        const { items } = await client.searchProducts(trimmed)
        if (seq !== this.seq) return
        this.items = items.filter((item) => item.active && !excludeIds.includes(item.id))
        this.state = 'ready'
      } catch {
        if (seq === this.seq) this.state = 'error'
      }
    },
    reset() {
      this.seq += 1
      this.query = ''
      this.items = []
      this.state = 'idle'
    }
  }
})
