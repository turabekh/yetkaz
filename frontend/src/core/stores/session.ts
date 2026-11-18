import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { LoginInput, Me } from '../api/types'

export type SessionStatus = 'unknown' | 'signed_in' | 'signed_out'

function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : 'unknown'
}

export const useSessionStore = defineStore('session', {
  state: () => ({
    status: 'unknown' as SessionStatus,
    me: null as Me | null,
    pending: false,
    errorCode: null as string | null
  }),
  getters: {
    roles: (state): string[] | null => (state.status === 'signed_in' && state.me ? state.me.roles : null)
  },
  actions: {
    async loadMe(client: ApiClient = api) {
      try {
        this.me = await client.me()
        this.status = 'signed_in'
      } catch (error) {
        this.me = null
        this.status = 'signed_out'
        this.errorCode = error instanceof ApiError && error.status === 401 ? null : codeOf(error)
      }
    },
    async ensureLoaded(client: ApiClient = api) {
      if (this.status === 'unknown') await this.loadMe(client)
    },
    async login(input: LoginInput, client: ApiClient = api): Promise<boolean> {
      this.pending = true
      this.errorCode = null
      try {
        this.me = await client.login({ username: input.username.trim(), password: input.password })
        this.status = 'signed_in'
        return true
      } catch (error) {
        this.errorCode = codeOf(error)
        return false
      } finally {
        this.pending = false
      }
    },
    sessionLost(): boolean {
      const wasSignedIn = this.status === 'signed_in'
      this.me = null
      this.status = 'signed_out'
      return wasSignedIn
    },
    async logout(client: ApiClient = api) {
      this.pending = true
      await client.logout().catch(() => undefined)
      this.me = null
      this.status = 'signed_out'
      this.errorCode = null
      this.pending = false
    }
  }
})
