import { defineStore } from 'pinia'
import { ordersApi, type OrdersApi, type OrderStatus } from '../api/orders'

export const activeOrdersPollMs = 30_000

export const activeOrderStatuses: readonly OrderStatus[] = ['confirmed', 'picking', 'awaiting_customer', 'packed', 'out_for_delivery', 'delivery_failed']

export interface ActiveOrder {
  id: string
  number: number
  status: OrderStatus
}

export const useActiveOrdersStore = defineStore('activeOrders', {
  state: () => ({ items: [] as ActiveOrder[], seq: 0 }),
  getters: {
    current: (state): ActiveOrder | null => state.items[0] ?? null,
    others: (state): number => Math.max(state.items.length - 1, 0)
  },
  actions: {
    async refresh(client: OrdersApi = ordersApi()) {
      const seq = ++this.seq
      try {
        const page = await client.list()
        if (seq !== this.seq) return
        this.items = page.items.filter((order) => activeOrderStatuses.includes(order.status)).map((order) => ({ id: order.id, number: order.number, status: order.status }))
      } catch {
        return
      }
    },
    clear() {
      this.seq += 1
      this.items = []
    }
  }
})
