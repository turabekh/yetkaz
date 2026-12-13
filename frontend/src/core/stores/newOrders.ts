import { defineStore } from 'pinia'
import { staffOrdersApi, type StaffOrdersApi } from '../api/staffOrders'
import { observeNewOrders, type AlertOrder } from '../domain/newOrderAlerts'

let client: StaffOrdersApi = staffOrdersApi()
let generation = 0

export function setStaffOrdersApi(next: StaffOrdersApi) {
  client = next
}

export const useNewOrdersStore = defineStore('newOrders', {
  state: () => ({
    count: 0,
    seenIds: null as string[] | null
  }),
  actions: {
    async refresh(): Promise<AlertOrder[]> {
      const token = ++generation
      try {
        const result = await client.newOrders()
        if (token !== generation || !Array.isArray(result.orders)) return []
        const observed = observeNewOrders(this.seenIds, result.orders)
        this.seenIds = observed.seen
        this.count = result.count
        return observed.fresh
      } catch {
        return []
      }
    },
    cancel() {
      generation += 1
    },
    resetForSession() {
      generation += 1
      this.$reset()
    }
  }
})
