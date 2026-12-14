import { defineStore } from 'pinia'
import { ordersApi, type ApprovalDecision, type Order, type OrdersApi } from '../api/orders'
import { errorCodeOf } from '../i18n/errors'
import { isTerminal } from '../domain/orderTracking'
import { cancelReasonValid } from '../domain/orderCancel'

export type OrdersLoadState = 'idle' | 'loading' | 'ready' | 'error'

function initial() {
  return {
    state: 'idle' as OrdersLoadState,
    items: [] as Order[],
    nextCursor: null as string | null,
    current: null as Order | null,
    currentState: 'idle' as OrdersLoadState,
    currentError: null as string | null,
    moreState: 'idle' as OrdersLoadState,
    seq: 0,
    currentSeq: 0,
    answeringId: null as string | null,
    answerError: null as string | null,
    cancelling: false,
    cancelError: null as string | null
  }
}

export const useOrdersStore = defineStore('orders', {
  state: initial,
  actions: {
    async loadList(client: OrdersApi = ordersApi()) {
      const seq = this.seq + 1
      this.seq = seq
      this.state = 'loading'
      try {
        const page = await client.list()
        if (seq !== this.seq) return
        this.items = page.items
        this.nextCursor = page.next_cursor
        this.moreState = 'idle'
        this.state = 'ready'
      } catch {
        if (seq !== this.seq) return
        this.state = 'error'
      }
    },
    async loadMore(client: OrdersApi = ordersApi()) {
      const cursor = this.nextCursor
      if (cursor === null || this.moreState === 'loading' || this.state !== 'ready') return
      const seq = this.seq
      this.moreState = 'loading'
      try {
        const page = await client.list(cursor)
        if (seq !== this.seq) return
        const known = new Set(this.items.map((order) => order.id))
        this.items = [...this.items, ...page.items.filter((order) => !known.has(order.id))]
        this.nextCursor = page.next_cursor
        this.moreState = 'ready'
      } catch {
        if (seq !== this.seq) return
        this.moreState = 'error'
      }
    },
    markMessagesRead(id: string) {
      if (this.current?.id === id && this.current.unread_messages) this.current = { ...this.current, unread_messages: 0 }
      this.items = this.items.map((order) => (order.id === id && order.unread_messages ? { ...order, unread_messages: 0 } : order))
    },
    remember(order: Order) {
      this.currentSeq += 1
      this.current = order
      this.currentState = 'ready'
      this.currentError = null
    },
    async loadOne(id: string, client: OrdersApi = ordersApi()) {
      const refreshing = this.current?.id === id && this.currentState === 'ready'
      const seq = this.currentSeq + 1
      this.currentSeq = seq
      if (!refreshing) {
        this.current = null
        this.currentState = 'loading'
        this.currentError = null
      }
      try {
        const order = await client.get(id)
        if (seq !== this.currentSeq) return
        this.current = order
        this.currentState = 'ready'
      } catch (error) {
        if (seq !== this.currentSeq || refreshing) return
        this.currentError = errorCodeOf(error)
        this.currentState = 'error'
      }
    },
    async checkStatus(id: string, client: OrdersApi = ordersApi()): Promise<boolean> {
      const order = this.current
      if (order?.id !== id || this.currentState !== 'ready') return true
      if (isTerminal(order.status)) return false
      const seq = this.currentSeq
      const poll = await client.status(id, order.version ?? null)
      if (seq !== this.currentSeq) return true
      if (poll.changed || poll.status !== order.status) await this.loadOne(id, client)
      const latest = this.current?.id === id ? this.current.status : poll.status
      return !isTerminal(latest)
    },
    async answer(requestId: string, decision: ApprovalDecision, client: OrdersApi = ordersApi()): Promise<boolean> {
      const order = this.current
      if (!order || this.answeringId) return false
      this.answeringId = requestId
      this.answerError = null
      const seq = this.currentSeq + 1
      this.currentSeq = seq
      try {
        const updated = await client.answer(order.id, requestId, decision)
        if (seq === this.currentSeq) this.current = updated
        return true
      } catch (error) {
        this.answerError = errorCodeOf(error)
        if (seq === this.currentSeq) await this.loadOne(order.id, client)
        return false
      } finally {
        this.answeringId = null
      }
    },
    async cancel(reason: string, client: OrdersApi = ordersApi()): Promise<boolean> {
      const order = this.current
      if (!order || this.cancelling) return false
      const trimmed = reason.trim()
      if (!cancelReasonValid(trimmed)) {
        this.cancelError = 'order.reason_invalid'
        return false
      }
      this.cancelling = true
      this.cancelError = null
      const seq = this.currentSeq + 1
      this.currentSeq = seq
      try {
        const updated = await client.cancel(order.id, trimmed === '' ? null : trimmed)
        if (seq === this.currentSeq) this.current = { ...order, ...updated }
        if (seq === this.currentSeq) await this.loadOne(order.id, client)
        return true
      } catch (error) {
        if (seq !== this.currentSeq) return false
        this.cancelError = errorCodeOf(error)
        await this.loadOne(order.id, client)
        return false
      } finally {
        this.cancelling = false
      }
    },
    clearCancelError() {
      this.cancelError = null
    },
    resetForSession() {
      const seq = this.seq + 1
      const currentSeq = this.currentSeq + 1
      this.$reset()
      this.seq = seq
      this.currentSeq = currentSeq
    }
  }
})
