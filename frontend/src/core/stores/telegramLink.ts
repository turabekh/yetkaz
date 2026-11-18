import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { TelegramLinkCode } from '../api/types'
import { useSessionStore } from './session'

function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : 'unknown'
}

export const useTelegramLinkStore = defineStore('telegramLink', {
  state: () => ({
    link: null as TelegramLinkCode | null,
    pending: false,
    unlinkPending: false,
    error: null as string | null,
    unlinked: false
  }),
  actions: {
    async requestCode(client: ApiClient = api): Promise<boolean> {
      if (this.pending) return false
      this.pending = true
      this.error = null
      this.unlinked = false
      try {
        this.link = await client.createTelegramLinkCode()
        return true
      } catch (error) {
        this.error = codeOf(error)
        return false
      } finally {
        this.pending = false
      }
    },
    async unlink(client: ApiClient = api): Promise<boolean> {
      if (this.unlinkPending) return false
      this.unlinkPending = true
      this.error = null
      this.unlinked = false
      try {
        const me = await client.unlinkTelegram()
        useSessionStore().setMe(me)
        this.link = null
        this.unlinked = true
        return true
      } catch (error) {
        this.error = codeOf(error)
        return false
      } finally {
        this.unlinkPending = false
      }
    },
    async refreshLinked(client: ApiClient = api) {
      await useSessionStore().loadMe(client)
    }
  }
})
