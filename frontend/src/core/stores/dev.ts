import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { DevHealth, DevSummary } from '../api/types'
import { devPollMs, documentVisibility, startPolling, type VisibilitySource } from '../domain/dev'

export type DevPageState = 'idle' | 'loading' | 'ready' | 'error' | 'unavailable'

const unavailableCode = 'dev.unavailable'

let stopPoll: (() => void) | null = null

function codeOf(reason: unknown): string {
  return reason instanceof ApiError ? reason.code : 'unknown'
}

export const useDevStore = defineStore('dev', {
  state: () => ({
    available: false,
    availabilityLoaded: false,
    availabilityUser: null as string | null,
    summary: null as DevSummary | null,
    health: null as DevHealth | null,
    state: 'idle' as DevPageState,
    errorCode: null as string | null
  }),
  actions: {
    async loadAvailability(userId: string | null, client: ApiClient = api) {
      if (userId === null) {
        this.resetAvailability()
        return
      }
      if (this.availabilityLoaded && this.availabilityUser === userId) return
      this.availabilityLoaded = true
      this.availabilityUser = userId
      this.available = false
      const available = await client
        .devAvailable()
        .then((result) => result.available)
        .catch(() => false)
      if (this.availabilityUser === userId) this.available = available
    },
    resetAvailability() {
      this.available = false
      this.availabilityLoaded = false
      this.availabilityUser = null
    },
    async refresh(client: ApiClient = api) {
      if (!this.summary && !this.health) this.state = 'loading'
      const [summary, health] = await Promise.allSettled([client.devSummary(), client.devHealth()])
      if (summary.status === 'fulfilled') this.summary = summary.value
      if (health.status === 'fulfilled') this.health = health.value
      const codes = [summary, health].flatMap((result) => (result.status === 'rejected' ? [codeOf(result.reason)] : []))
      if (codes.includes(unavailableCode)) {
        this.state = 'unavailable'
        this.errorCode = null
        return
      }
      this.errorCode = codes[0] ?? null
      this.state = this.summary || this.health ? 'ready' : 'error'
    },
    startPolling(client: ApiClient = api, visibility: VisibilitySource = documentVisibility()) {
      this.stopPolling()
      stopPoll = startPolling(() => this.refresh(client), devPollMs, visibility)
    },
    stopPolling() {
      stopPoll?.()
      stopPoll = null
    }
  }
})
