import { defineStore } from 'pinia'
import { ApiError } from '../api/errors'
import { staffChatUnreadApi, type ChatUnreadOrder, type StaffChatUnreadApi } from '../api/orderChat'

export type ChatUnreadState = 'idle' | 'ready' | 'error'

export const staffChatUnreadPollMs = 15000

interface Deps {
  client: StaffChatUnreadApi
  setTimer: (fn: () => void, ms: number) => unknown
  clearTimer: (handle: unknown) => void
}

let deps: Deps = {
  client: staffChatUnreadApi(),
  setTimer: (fn, ms) => setTimeout(fn, ms),
  clearTimer: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>)
}
let timer: unknown = null
let watchers = 0
let generation = 0

export function setStaffChatUnreadDeps(next: Partial<Deps>) {
  deps = { ...deps, ...next }
}

function disarm() {
  if (timer !== null) deps.clearTimer(timer)
  timer = null
}

function initial() {
  return {
    state: 'idle' as ChatUnreadState,
    total: 0,
    orders: [] as ChatUnreadOrder[],
    seq: 0
  }
}

export const useStaffChatUnreadStore = defineStore('staffChatUnread', {
  state: initial,
  getters: {
    unreadFor: (state) => (orderId: string | null | undefined): number => state.orders.find((row) => row.order_id === orderId)?.unread ?? 0
  },
  actions: {
    start(): () => void {
      const mine = generation
      let active = true
      watchers += 1
      if (watchers === 1) void this.refresh()
      return () => {
        if (!active) return
        active = false
        if (mine !== generation) return
        watchers -= 1
        if (watchers === 0) {
          disarm()
          this.seq += 1
        }
      }
    },
    arm() {
      disarm()
      if (watchers === 0) return
      const mine = generation
      timer = deps.setTimer(() => {
        timer = null
        if (mine === generation && watchers > 0) void this.refresh()
      }, staffChatUnreadPollMs)
    },
    async refresh() {
      disarm()
      const mine = generation
      const seq = ++this.seq
      try {
        const summary = await deps.client.unread()
        if (mine !== generation || seq !== this.seq) return
        this.total = summary.total
        this.orders = summary.orders
        this.state = 'ready'
      } catch (error) {
        if (mine !== generation || seq !== this.seq) return
        const status = error instanceof ApiError ? error.status : 0
        if (status === 401 || status === 403) {
          this.total = 0
          this.orders = []
          this.state = 'ready'
          if (status === 401) return
        } else if (this.state !== 'ready') {
          this.state = 'error'
        }
      }
      this.arm()
    },
    resetForSession() {
      disarm()
      generation += 1
      watchers = 0
      this.$patch(initial())
    }
  }
})
