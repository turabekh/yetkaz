import { defineStore } from 'pinia'
import { paymeApi, type PaymeApi, type PaymeSimulation } from '../api/payme'
import { ordersApi, type OrdersApi } from '../api/orders'
import { errorCodeOf } from '../i18n/errors'
import { openPaymentLink, type LinkOpener } from './clickPay'

function initial() {
  return {
    pendingId: null as string | null,
    errorCode: null as string | null,
    seq: 0,
    simulating: false,
    simulation: null as PaymeSimulation | null,
    simulateError: null as string | null,
    simSeq: 0
  }
}

export const usePaymePayStore = defineStore('paymePay', {
  state: initial,
  actions: {
    async pay(orderId: string, client: OrdersApi = ordersApi(), open: LinkOpener = openPaymentLink): Promise<boolean> {
      if (this.pendingId !== null) return false
      const seq = this.seq + 1
      this.seq = seq
      this.pendingId = orderId
      this.errorCode = null
      try {
        const { url } = await client.paymeLink(orderId)
        if (seq !== this.seq) return false
        open(url)
        return true
      } catch (error) {
        if (seq !== this.seq) return false
        this.errorCode = errorCodeOf(error)
        return false
      } finally {
        if (seq === this.seq) this.pendingId = null
      }
    },
    async simulate(orderId: string, client: PaymeApi = paymeApi()): Promise<void> {
      const seq = this.simSeq + 1
      this.simSeq = seq
      this.simulating = true
      this.simulation = null
      this.simulateError = null
      try {
        const result = await client.simulate(orderId.trim())
        if (seq !== this.simSeq) return
        this.simulation = result
      } catch (error) {
        if (seq !== this.simSeq) return
        this.simulateError = errorCodeOf(error)
      } finally {
        if (seq === this.simSeq) this.simulating = false
      }
    },
    resetForSession() {
      const seq = this.seq + 1
      const simSeq = this.simSeq + 1
      this.$reset()
      this.seq = seq
      this.simSeq = simSeq
    }
  }
})
