import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { CustomerLoginInput, CustomerRegisterInput, Impersonator, LoginInput, Me, ProfileUpdateInput } from '../api/types'
import { canonicalPhone } from '../domain/phone'
import { homeFor } from '../auth/access'
import { usePosCartStore, useQuickSellStore } from './quickSell'
import { usePosStore } from './pos'
import { usePosReturnStore } from './posReturn'
import { usePosDocsStore } from './posDocs'
import { useSalesStore } from './sales'
import { useTelegramLinkStore } from './telegramLink'
import { useStaffChatUnreadStore } from './staffChatUnread'
import { useAddressesStore } from './addresses'
import { useCheckoutStore } from './checkout'
import { useClickPayStore } from './clickPay'
import { usePaymePayStore } from './paymePay'
import { useOrdersStore } from './orders'
import { usePickListStore, usePickQueueStore } from './picking'
import { usePackingStore } from './packing'
import { useOutgoingOrdersStore } from './outgoingOrders'
import { useOrderSendStore } from './orderSend'
import { useCourierStore } from './courier'
import { usePaymentsStore } from './payments'
import { useBuyAgainStore } from './buyAgain'
import { useAdminOrderStore } from './adminOrders'
import { useOperationsStore } from './operations'
import { useVoiceStore } from './voice'
import { useAliasesStore } from './aliases'
import { useDashboardItemsStore, useDashboardStore } from './dashboard'
import { useNewOrdersStore } from './newOrders'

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
  usePosCartStore().$reset()
  usePosStore().$reset()
  usePosReturnStore().$reset()
  usePosDocsStore().$reset()
  useSalesStore().$reset()
  useTelegramLinkStore().$reset()
  useAddressesStore().resetForSession()
  useCheckoutStore().resetForSession()
  useClickPayStore().resetForSession()
  usePaymePayStore().resetForSession()
  useOrdersStore().resetForSession()
  usePickQueueStore().$reset()
  useOutgoingOrdersStore().resetForSession()
  usePickListStore().resetForSession()
  usePackingStore().resetForSession()
  useOrderSendStore().resetForSession()
  useCourierStore().resetForSession()
  usePaymentsStore().resetForSession()
  useBuyAgainStore().resetForSession()
  useAdminOrderStore().$reset()
  useDashboardStore().resetForSession()
  useDashboardItemsStore().resetForSession()
  useOperationsStore().resetForSession()
  useVoiceStore().resetForSession()
  useAliasesStore().resetForSession()
  useNewOrdersStore().resetForSession()
  useStaffChatUnreadStore().resetForSession()
}

const sessionScopedMessages = {
  profilePending: false,
  profileError: null,
  impersonationError: null,
  impersonationNotice: null
} as const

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
    loadingMe: false,
    profilePending: false,
    profileError: null as string | null,
    telegramAttempted: false,
    telegramError: null as string | null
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
      this.$patch(sessionScopedMessages)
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
    async registerCustomer(input: CustomerRegisterInput, client: ApiClient = api): Promise<boolean> {
      return this.customerAuth(() =>
        client.registerCustomer({
          phone: canonicalPhone(input.phone),
          password: input.password,
          full_name: input.full_name.trim(),
          locale: input.locale
        })
      )
    },
    async loginCustomer(input: CustomerLoginInput, client: ApiClient = api): Promise<boolean> {
      return this.customerAuth(() => client.loginCustomer({ phone: canonicalPhone(input.phone), password: input.password }))
    },
    async customerAuth(call: () => Promise<Me>): Promise<boolean> {
      this.pending = true
      this.errorCode = null
      this.$patch(sessionScopedMessages)
      try {
        resetSessionScopedStores()
        this.me = await call()
        this.status = 'signed_in'
        return true
      } catch (error) {
        this.errorCode = codeOf(error)
        return false
      } finally {
        this.pending = false
      }
    },
    async signInWithTelegram(initData: string, client: ApiClient = api): Promise<boolean> {
      if (this.telegramAttempted || this.pending) return false
      this.telegramAttempted = true
      this.telegramError = null
      this.pending = true
      resetSessionScopedStores()
      try {
        this.me = await client.telegramWebAppSignIn(initData)
        this.status = 'signed_in'
        return true
      } catch (error) {
        this.me = null
        this.status = 'signed_out'
        this.telegramError = codeOf(error)
        return false
      } finally {
        this.pending = false
      }
    },
    setMe(me: Me) {
      this.me = me
    },
    async updateProfile(input: ProfileUpdateInput, client: ApiClient = api): Promise<boolean> {
      if (this.profilePending) return false
      this.profilePending = true
      this.profileError = null
      try {
        this.me = await client.updateProfile(input)
        return true
      } catch (error) {
        this.profileError = codeOf(error)
        return false
      } finally {
        this.profilePending = false
      }
    },
    clearError() {
      this.errorCode = null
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
      this.$patch(sessionScopedMessages)
      this.me = null
      this.status = 'signed_out'
      return wasSignedIn
    },
    async logout(client: ApiClient = api) {
      this.pending = true
      await client.logout().catch(() => undefined)
      resetSessionScopedStores()
      this.$patch(sessionScopedMessages)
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
