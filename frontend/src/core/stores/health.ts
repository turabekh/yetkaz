import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'

export type HealthState = 'idle' | 'loading' | 'ok' | 'down'

export const useHealthStore = defineStore('health', {
  state: () => ({
    state: 'idle' as HealthState,
    version: null as string | null,
    errorCode: null as string | null
  }),
  actions: {
    async check(client: ApiClient = api) {
      this.state = 'loading'
      this.errorCode = null
      try {
        const health = await client.getHealth()
        this.version = health.version
        this.state = health.status === 'ok' ? 'ok' : 'down'
      } catch (error) {
        this.version = null
        this.errorCode = error instanceof ApiError ? error.code : 'unknown'
        this.state = 'down'
      }
    }
  }
})
