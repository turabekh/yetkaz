import { defineStore } from 'pinia'
import { salesApi, type Sale, type SalesApi } from '../api/sales'
import { errorCodeOf } from '../i18n/errors'

type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export const useSalesStore = defineStore('sales', {
  state: () => ({
    items: [] as Sale[],
    totals: { cash: 0, card: 0, count: 0 },
    state: 'idle' as LoadState,
    errorCode: null as string | null,
    selectedId: null as string | null,
    voiding: false,
    voidError: null as string | null
  }),
  getters: {
    selected: (state): Sale | null => state.items.find((sale) => sale.id === state.selectedId) ?? null
  },
  actions: {
    async load(client: SalesApi = salesApi()) {
      this.state = 'loading'
      this.errorCode = null
      try {
        const day = await client.today()
        this.items = day.items
        this.totals = day.totals
        this.state = 'ready'
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    select(id: string | null) {
      this.selectedId = id
      this.voidError = null
    },
    async voidSale(id: string, reason: string, client: SalesApi = salesApi()): Promise<boolean> {
      if (this.voiding) return false
      this.voiding = true
      this.voidError = null
      try {
        await client.void(id, reason)
        await this.load(client)
        return true
      } catch (error) {
        this.voidError = errorCodeOf(error)
        return false
      } finally {
        this.voiding = false
      }
    }
  }
})
