import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { Impersonator, LoginInput, Me } from '../api/types'
import { homeFor } from '../auth/access'
import { useQuickSellStore } from './quickSell'
import { useSalesStore } from './sales'

export type SessionStatus = 'unknown' | 'signed_in' | 'signed_out'

export const impersonationReturnPath = '/admin/staff'

const impersonationEndedCode = 'impersonation.ended'

async function fetchMe(client: ApiClient): Promise<Me> {
  try {
    return await client.me()
  } catch (error) {
    if (codeOf(error) !== impersonationEndedCode) throw error
    return client.me()
  }
}

function resetSessionScopedStores() {
  useQuickSellStore().$reset()
  useSalesStore().$reset()
}

function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : 'unknown'
}

export const useSessionStore = defineStore('session', {
  state: () => ({
    status: 'unknown' as SessionStatus,
    me: null as Me | null,
    pending: false,
    errorCode: null as string | null,
    impersonationPending: false,
    impersonationError: null as string | null,
    impersonationNotice: null as string | null,
    loadingMe: false
  }),
  getters: {
    roles: (state): string[] | null => (state.status === 'signed_in' && state.me ? state.me.roles : null),
    impersonator: (state): Impersonator | null =>
      state.status === 'signed_in' && state.me ? state.me.impersonator ?? null : null
  },
  actions: {
    async loadMe(client: ApiClient = api) {
      this.loadingMe = true
      try {
        this.me = await fetchMe(client)
        this.status = 'signed_in'
      } catch (error) {
        this.me = null
        this.status = 'signed_out'
        this.errorCode = error instanceof ApiError && error.status === 401 ? null : codeOf(error)
      } finally {
        this.loadingMe = false
      }
    },
    async ensureLoaded(client: ApiClient = api) {
      if (this.status === 'unknown') await this.loadMe(client)
    },
    async login(input: LoginInput, client: ApiClient = api): Promise<boolean> {
      this.pending = true
      this.errorCode = null
      try {
        resetSessionScopedStores()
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
    async startImpersonation(userId: string, client: ApiClient = api): Promise<string | null> {
      if (this.impersonationPending) return null
      this.impersonationPending = true
      this.impersonationError = null
      this.impersonationNotice = null
      resetSessionScopedStores()
      try {
        await client.startImpersonation(userId)
        await this.loadMe(client)
        return this.roles ? homeFor(this.roles) : null
      } catch (error) {
        this.impersonationError = codeOf(error)
        await this.loadMe(client)
        return null
      } finally {
        this.impersonationPending = false
      }
    },
    async stopImpersonation(client: ApiClient = api): Promise<boolean> {
      if (this.impersonationPending) return false
      this.impersonationPending = true
      this.impersonationError = null
      resetSessionScopedStores()
      let ok = true
      try {
        await client.stopImpersonation()
      } catch (error) {
        const code = codeOf(error)
        ok = code === 'impersonation.not_active'
        if (!ok) this.impersonationError = code
      }
      await this.loadMe(client)
      this.impersonationPending = false
      return ok
    },
    clearImpersonationError() {
      this.impersonationError = null
    },
    async impersonationEnded(client: ApiClient = api) {
      this.impersonationNotice = impersonationEndedCode
      if (this.loadingMe) return
      await this.loadMe(client)
    },
    dismissImpersonationNotice() {
      this.impersonationNotice = null
    },
    sessionLost(): boolean {
      const wasSignedIn = this.status === 'signed_in'
      resetSessionScopedStores()
      this.me = null
      this.status = 'signed_out'
      return wasSignedIn
    },
    async logout(client: ApiClient = api) {
      this.pending = true
      await client.logout().catch(() => undefined)
      resetSessionScopedStores()
      this.me = null
      this.status = 'signed_out'
      this.errorCode = null
      this.pending = false
    }
  }
})

export function bindImpersonationEnded(client: ApiClient = api) {
  client.setOnImpersonationEnded(() => {
    void useSessionStore().impersonationEnded(client)
  })
}
