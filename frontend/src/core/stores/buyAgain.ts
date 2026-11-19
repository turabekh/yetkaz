import { defineStore } from 'pinia'
import { buyAgainApi, type BuyAgainApi, type FrequentItem, type ReorderSkipped } from '../api/buyAgain'
import { errorCodeOf } from '../i18n/errors'
import { useCartStore } from './cart'

export type BuyAgainLoadState = 'idle' | 'loading' | 'ready' | 'error'

export interface ReorderOutcome {
  orderId: string
  addedCount: number
  skipped: ReorderSkipped[]
}

function initial() {
  return {
    owner: null as string | null,
    state: 'idle' as BuyAgainLoadState,
    items: [] as FrequentItem[],
    seq: 0,
    reorderSeq: 0,
    reorderingId: null as string | null,
    reorderErrorOrder: null as string | null,
    reorderError: null as string | null,
    outcome: null as ReorderOutcome | null
  }
}

function isCustomerOwner(owner: string | null): boolean {
  return owner !== null && owner.startsWith('user:')
}

export const useBuyAgainStore = defineStore('buyAgain', {
  state: initial,
  actions: {
    async syncOwner(owner: string | null, client: BuyAgainApi = buyAgainApi()) {
      if (owner === this.owner) return
      this.resetForSession()
      this.owner = owner
      if (isCustomerOwner(owner)) await this.loadFrequent(client)
    },
    async loadFrequent(client: BuyAgainApi = buyAgainApi()) {
      if (!isCustomerOwner(this.owner)) return
      const seq = this.seq + 1
      this.seq = seq
      this.state = 'loading'
      try {
        const page = await client.frequent()
        if (seq !== this.seq) return
        this.items = page.items
        this.state = 'ready'
      } catch {
        if (seq !== this.seq) return
        this.items = []
        this.state = 'error'
      }
    },
    async refresh(client: BuyAgainApi = buyAgainApi()) {
      if (this.state === 'loading') return
      await this.loadFrequent(client)
    },
    invalidate(client: BuyAgainApi = buyAgainApi()) {
      void this.loadFrequent(client)
    },
    async reorder(orderId: string, client: BuyAgainApi = buyAgainApi()): Promise<boolean> {
      if (this.reorderingId !== null) return false
      const seq = this.reorderSeq + 1
      this.reorderSeq = seq
      this.reorderingId = orderId
      this.reorderError = null
      this.reorderErrorOrder = null
      this.outcome = null
      try {
        const result = await useCartStore().runWrite(() => client.reorder(orderId))
        if (seq !== this.reorderSeq) return false
        if (result === null) return false
        this.outcome = { orderId, addedCount: result.added.length, skipped: result.skipped }
        return true
      } catch (error) {
        if (seq !== this.reorderSeq) return false
        this.reorderError = errorCodeOf(error)
        this.reorderErrorOrder = orderId
        return false
      } finally {
        if (seq === this.reorderSeq) this.reorderingId = null
      }
    },
    clearOutcome() {
      this.outcome = null
      this.reorderError = null
      this.reorderErrorOrder = null
    },
    resetForSession() {
      const seq = this.seq + 1
      const reorderSeq = this.reorderSeq + 1
      this.$reset()
      this.seq = seq
      this.reorderSeq = reorderSeq
    }
  }
})
