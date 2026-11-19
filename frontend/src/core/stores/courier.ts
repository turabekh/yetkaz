import { defineStore } from 'pinia'
import { courierApi, type CourierApi, type Delivery, type ProblemReason } from '../api/courier'
import { collectsCash, isActiveDelivery, parseCash, problemNoteMax } from '../domain/courier'
import { errorCodeOf } from '../i18n/errors'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'
export type CourierAction = 'picked_up' | 'delivered' | 'problem'

export const useCourierStore = defineStore('courier', {
  state: () => ({
    items: [] as Delivery[],
    cashTotal: 0,
    state: 'idle' as LoadState,
    seq: 0,
    generation: 0,
    pendingId: null as string | null,
    pendingAction: null as CourierAction | null,
    actionErrorCode: null as string | null,
    actionErrorId: null as string | null
  }),
  getters: {
    active: (state) => state.items.filter(isActiveDelivery),
    done: (state) => state.items.filter((item) => !isActiveDelivery(item))
  },
  actions: {
    resetForSession() {
      const generation = this.generation + 1
      const seq = this.seq + 1
      this.$reset()
      this.generation = generation
      this.seq = seq
    },
    async load(client: CourierApi = courierApi()) {
      const seq = this.seq + 1
      this.seq = seq
      if (this.state !== 'ready') this.state = 'loading'
      try {
        const page = await client.list()
        if (seq !== this.seq) return
        this.items = page.items
        this.cashTotal = page.cash_total
        this.state = 'ready'
      } catch {
        if (seq !== this.seq) return
        if (this.state !== 'ready') this.state = 'error'
      }
    },
    async act(id: string, kind: CourierAction, action: () => Promise<Delivery>, client: CourierApi): Promise<boolean> {
      if (this.pendingId) return false
      const generation = this.generation
      this.pendingId = id
      this.pendingAction = kind
      this.actionErrorCode = null
      this.actionErrorId = null
      try {
        const delivery = await action()
        if (generation !== this.generation) return false
        this.seq += 1
        this.items = this.items.map((item) => (item.id === delivery.id ? delivery : item))
        void this.load(client)
        return true
      } catch (error) {
        if (generation !== this.generation) return false
        this.actionErrorCode = errorCodeOf(error)
        this.actionErrorId = id
        void this.load(client)
        return false
      } finally {
        if (generation === this.generation) {
          this.pendingId = null
          this.pendingAction = null
        }
      }
    },
    pickedUp(id: string, client: CourierApi = courierApi()) {
      return this.act(id, 'picked_up', () => client.pickedUp(id), client)
    },
    delivered(delivery: Delivery, cashText: string, client: CourierApi = courierApi()) {
      let cash: number | null = null
      if (collectsCash(delivery)) {
        cash = parseCash(cashText)
        if (cash === null) {
          this.actionErrorCode = 'delivery.cash_invalid'
          this.actionErrorId = delivery.id
          return Promise.resolve(false)
        }
      }
      return this.act(delivery.id, 'delivered', () => client.delivered(delivery.id, cash), client)
    },
    problem(id: string, reason: ProblemReason, note: string, client: CourierApi = courierApi()) {
      const cleaned = note.trim().slice(0, problemNoteMax) || null
      return this.act(id, 'problem', () => client.problem(id, reason, cleaned), client)
    }
  }
})
