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
    actionErrorId: null as string | null,
    onShift: false,
    shiftPending: false,
    shiftSeq: 0,
    shiftErrorCode: null as string | null,
    takePendingId: null as string | null,
    takeErrorCode: null as string | null,
    takeErrorId: null as string | null
  }),
  getters: {
    active: (state) => state.items.filter(isActiveDelivery),
    done: (state) => state.items.filter((item) => !isActiveDelivery(item))
  },
  actions: {
    resetForSession() {
      const generation = this.generation + 1
      const seq = this.seq + 1
      const shiftSeq = this.shiftSeq + 1
      this.$reset()
      this.generation = generation
      this.seq = seq
      this.shiftSeq = shiftSeq
    },
    async load(client: CourierApi = courierApi()) {
      const seq = this.seq + 1
      this.seq = seq
      const shiftSeq = this.shiftSeq
      if (this.state !== 'ready') this.state = 'loading'
      try {
        const page = await client.list()
        if (seq !== this.seq) return
        this.items = page.items
        this.cashTotal = page.cash_total
        if (!this.shiftPending && shiftSeq === this.shiftSeq && typeof page.on_shift === 'boolean') this.onShift = page.on_shift
        this.state = 'ready'
      } catch {
        if (seq !== this.seq) return
        if (this.state !== 'ready') this.state = 'error'
      }
    },
    async setShift(onShift: boolean, client: CourierApi = courierApi()): Promise<boolean> {
      if (this.shiftPending) return false
      const generation = this.generation
      const shiftSeq = this.shiftSeq + 1
      this.shiftSeq = shiftSeq
      const previous = this.onShift
      this.shiftPending = true
      this.shiftErrorCode = null
      this.onShift = onShift
      try {
        const result = await client.setShift(onShift)
        if (generation !== this.generation || shiftSeq !== this.shiftSeq) return false
        this.onShift = result.on_shift
        return true
      } catch (error) {
        if (generation !== this.generation || shiftSeq !== this.shiftSeq) return false
        this.onShift = previous
        this.shiftErrorCode = errorCodeOf(error)
        return false
      } finally {
        if (generation === this.generation && shiftSeq === this.shiftSeq) this.shiftPending = false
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
    async take(orderId: string, client: CourierApi = courierApi()): Promise<boolean> {
      if (this.takePendingId) return false
      const generation = this.generation
      this.takePendingId = orderId
      this.takeErrorCode = null
      this.takeErrorId = null
      try {
        const delivery = await client.take(orderId)
        if (generation !== this.generation) return false
        this.seq += 1
        this.items = [delivery, ...this.items.filter((item) => item.id !== delivery.id)]
        return true
      } catch (error) {
        if (generation !== this.generation) return false
        this.takeErrorCode = errorCodeOf(error)
        this.takeErrorId = orderId
        return false
      } finally {
        if (generation === this.generation) this.takePendingId = null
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
