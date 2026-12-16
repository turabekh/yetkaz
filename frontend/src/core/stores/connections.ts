import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { Setting, TelegramStatus } from '../api/types'
import {
  cardOf,
  connectionCards,
  isFieldChanged,
  plainBaseline,
  telegramDisplayState,
  telegramTokenKey,
  type ConnectionCardId,
  type TelegramDisplayState
} from '../domain/connections'
import { parseDraft } from '../domain/settings'
import { useSettingsStore } from './settings'

export const telegramPollMs = 20000
const checksAfterSave = 3

export interface ConnectionError {
  key: string | null
  code: string
  reason: string | null
}

function errorOf(error: unknown, key: string): ConnectionError {
  if (!(error instanceof ApiError)) return { key, code: 'unknown', reason: null }
  return { key, code: error.code, reason: error.fields?.[key] ?? null }
}

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([name]) => name !== key))
}

let pollTimer: ReturnType<typeof setTimeout> | null = null

function clearPollTimer() {
  if (pollTimer !== null) clearTimeout(pollTimer)
  pollTimer = null
}

export const useConnectionsStore = defineStore('connections', {
  state: () => ({
    drafts: {} as Record<string, string>,
    pending: {} as Record<string, boolean>,
    errors: {} as Record<string, ConnectionError>,
    savedCard: null as ConnectionCardId | null,
    telegram: null as TelegramStatus | null,
    checksLeft: 0,
    statusSeq: 0,
    active: false
  }),
  getters: {
    telegramState: (state): TelegramDisplayState | null => telegramDisplayState(state.telegram, state.checksLeft)
  },
  actions: {
    settingOf(key: string): Setting | undefined {
      return useSettingsStore().items.find((item) => item.key === key)
    },
    syncPlainDrafts() {
      const plain = connectionCards.flatMap((card) => card.fields).filter((field) => !field.secret)
      this.drafts = Object.fromEntries(plain.map((field) => [field.key, plainBaseline(this.settingOf(field.key))]))
    },
    async open(client: ApiClient = api) {
      this.active = true
      this.errors = {}
      this.savedCard = null
      this.checksLeft = 0
      await useSettingsStore().load(client)
      if (!this.active) return
      this.syncPlainDrafts()
      await this.refreshStatus(client)
    },
    close() {
      this.active = false
      clearPollTimer()
      this.statusSeq += 1
      this.drafts = {}
      this.errors = {}
      this.pending = {}
      this.savedCard = null
      this.telegram = null
      this.checksLeft = 0
    },
    setDraft(key: string, draft: string) {
      this.drafts = { ...this.drafts, [key]: draft }
      this.savedCard = null
    },
    changedKeys(id: ConnectionCardId): string[] {
      return cardOf(id)
        .fields.filter((field) => isFieldChanged(field, this.settingOf(field.key), this.drafts[field.key] ?? ''))
        .map((field) => field.key)
    },
    canSave(id: ConnectionCardId): boolean {
      return this.pending[id] !== true && this.changedKeys(id).length > 0
    },
    async saveCard(id: ConnectionCardId, client: ApiClient = api) {
      if (!this.canSave(id)) return
      const settings = useSettingsStore()
      this.pending = { ...this.pending, [id]: true }
      this.errors = without(this.errors, id)
      this.savedCard = null
      let tokenSaved = false
      try {
        for (const field of cardOf(id).fields) {
          const key = field.key
          const setting = this.settingOf(key)
          const draft = (this.drafts[key] ?? '').trim()
          if (!isFieldChanged(field, setting, draft)) continue
          try {
            let updated: Setting
            if (draft === '') {
              updated = await client.resetSetting(key)
            } else {
              const parsed = parseDraft(setting?.type ?? 'str', draft)
              if (!parsed.ok) {
                this.errors = { ...this.errors, [id]: { key, code: 'settings.invalid', reason: parsed.reason } }
                return
              }
              updated = await client.updateSetting(key, parsed.value)
            }
            settings.replace(updated)
            this.drafts = { ...this.drafts, [key]: field.secret ? '' : plainBaseline(updated) }
            if (key === telegramTokenKey) tokenSaved = true
          } catch (error) {
            this.errors = { ...this.errors, [id]: errorOf(error, key) }
            return
          }
        }
        this.savedCard = id
      } finally {
        this.pending = without(this.pending, id)
        if (tokenSaved && this.active) {
          this.checksLeft = checksAfterSave
          void this.refreshStatus(client)
        }
      }
    },
    async clearCard(id: ConnectionCardId, client: ApiClient = api) {
      if (this.pending[id]) return
      const settings = useSettingsStore()
      this.pending = { ...this.pending, [id]: true }
      this.errors = without(this.errors, id)
      this.savedCard = null
      try {
        for (const field of cardOf(id).fields) {
          if (this.settingOf(field.key)?.source !== 'shop') continue
          try {
            const updated = await client.resetSetting(field.key)
            settings.replace(updated)
            this.drafts = { ...this.drafts, [field.key]: field.secret ? '' : plainBaseline(updated) }
          } catch (error) {
            this.errors = { ...this.errors, [id]: errorOf(error, field.key) }
            return
          }
        }
      } finally {
        this.pending = without(this.pending, id)
        if (id === 'telegram' && this.active) {
          this.checksLeft = 0
          void this.refreshStatus(client)
        }
      }
    },
    async refreshStatus(client: ApiClient = api) {
      clearPollTimer()
      const seq = ++this.statusSeq
      try {
        const status = await client.telegramStatus()
        if (seq !== this.statusSeq || !this.active) return
        this.telegram = status
      } catch (error) {
        if (seq !== this.statusSeq || !this.active) return
        if (error instanceof ApiError && error.status === 404) this.telegram = null
      }
      if (this.telegramState !== 'pending') return
      pollTimer = setTimeout(() => {
        pollTimer = null
        if (!this.active) return
        if (this.checksLeft > 0) this.checksLeft -= 1
        void this.refreshStatus(client)
      }, telegramPollMs)
    }
  }
})
