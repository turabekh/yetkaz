import { defineStore } from 'pinia'
import { orderSendApi, type OrderSendApi, type SendCourier, type SendState, type SentDelivery } from '../api/picking'
import { errorCodeOf } from '../i18n/errors'

export type SendLoadState = 'idle' | 'loading' | 'ready' | 'error'
export const outsidePending = 'outside'
export const assignDisabledCode = 'delivery.picker_assign_disabled'

export const useOrderSendStore = defineStore('orderSend', {
  state: () => ({
    orderId: null as string | null,
    orderStatus: null as string | null,
    delivery: null as SentDelivery | null,
    state: 'idle' as SendLoadState,
    errorCode: null as string | null,
    couriers: [] as SendCourier[],
    couriersState: 'idle' as SendLoadState,
    couriersError: null as string | null,
    pending: null as string | null,
    actionError: null as string | null,
    loadSeq: 0,
    couriersSeq: 0,
    sendSeq: 0
  }),
  getters: {
    assignDisabled: (state) => state.couriersError === assignDisabledCode || state.actionError === assignDisabledCode
  },
  actions: {
    async load(orderId: string, client: OrderSendApi = orderSendApi()) {
      this.loadSeq += 1
      const seq = this.loadSeq
      if (this.orderId !== orderId) {
        this.sendSeq += 1
        this.pending = null
        this.orderId = orderId
        this.orderStatus = null
        this.delivery = null
        this.actionError = null
      }
      this.state = 'loading'
      this.errorCode = null
      try {
        const sent = await client.delivery(orderId)
        if (seq !== this.loadSeq) return
        this.orderStatus = sent.order_status
        this.delivery = sent.delivery
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.loadSeq) return
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    async loadCouriers(client: OrderSendApi = orderSendApi()) {
      this.couriersSeq += 1
      const seq = this.couriersSeq
      this.couriersState = 'loading'
      this.couriersError = null
      try {
        const found = await client.couriers()
        if (seq !== this.couriersSeq) return
        this.couriers = found.items
        this.couriersState = 'ready'
      } catch (error) {
        if (seq !== this.couriersSeq) return
        this.couriers = []
        this.couriersError = errorCodeOf(error)
        this.couriersState = 'error'
      }
    },
    async run(key: string, call: (orderId: string) => Promise<SendState>): Promise<boolean> {
      const orderId = this.orderId
      if (!orderId || this.pending !== null) return false
      this.sendSeq += 1
      const seq = this.sendSeq
      this.pending = key
      this.actionError = null
      try {
        const sent = await call(orderId)
        if (seq !== this.sendSeq) return false
        this.loadSeq += 1
        this.orderStatus = sent.order_status
        this.delivery = sent.delivery
        this.state = 'ready'
        this.errorCode = null
        return true
      } catch (error) {
        if (seq !== this.sendSeq) return false
        this.actionError = errorCodeOf(error)
        return false
      } finally {
        if (seq === this.sendSeq) this.pending = null
      }
    },
    sendCourier(courierId: string, client: OrderSendApi = orderSendApi()): Promise<boolean> {
      return this.run(courierId, (orderId) => client.sendCourier(orderId, courierId))
    },
    async sendOutside(name: string, phone: string, client: OrderSendApi = orderSendApi()): Promise<boolean> {
      const cleanName = name.trim()
      const cleanPhone = phone.trim()
      if (this.pending !== null) return false
      if (!cleanName || !cleanPhone) {
        this.actionError = 'delivery.outside_invalid'
        return false
      }
      return this.run(outsidePending, (orderId) => client.sendOutside(orderId, cleanName, cleanPhone))
    },
    resetForSession() {
      const loadSeq = this.loadSeq + 1
      const couriersSeq = this.couriersSeq + 1
      const sendSeq = this.sendSeq + 1
      this.$reset()
      this.loadSeq = loadSeq
      this.couriersSeq = couriersSeq
      this.sendSeq = sendSeq
    }
  }
})
