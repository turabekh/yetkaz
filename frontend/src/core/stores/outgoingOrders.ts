import { defineStore } from 'pinia'
import { pickingApi, type OutgoingItem, type PickingApi } from '../api/picking'
import { errorCodeOf } from '../i18n/errors'

export type OutgoingState = 'idle' | 'loading' | 'ready' | 'error'

let sequence = 0

export const useOutgoingOrdersStore = defineStore('outgoingOrders', {
  state: () => ({
    toSend: [] as OutgoingItem[],
    onTheWay: [] as OutgoingItem[],
    state: 'idle' as OutgoingState,
    errorCode: null as string | null
  }),
  actions: {
    async load(client: PickingApi = pickingApi()) {
      const token = ++sequence
      this.state = 'loading'
      this.errorCode = null
      try {
        const result = await client.outgoing()
        if (token !== sequence) return
        this.toSend = result.to_send
        this.onTheWay = result.on_the_way
        this.state = 'ready'
      } catch (error) {
        if (token !== sequence) return
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    async refresh(client: PickingApi = pickingApi()) {
      if (this.state !== 'ready') return this.load(client)
      const token = ++sequence
      try {
        const result = await client.outgoing()
        if (token !== sequence) return
        this.toSend = result.to_send
        this.onTheWay = result.on_the_way
      } catch {
        return
      }
    },
    resetForSession() {
      sequence += 1
      this.$reset()
    }
  }
})
