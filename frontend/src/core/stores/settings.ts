import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { Setting } from '../api/types'
import { isConnectionKey } from '../domain/connections'
import { draftOf, groupSettings, isDirty, matchesSearch, parseDraft, type SettingSection } from '../domain/settings'

export type SettingsListState = 'idle' | 'loading' | 'ready' | 'error'

export interface RowError {
  code: string
  reason: string | null
}

function rowErrorOf(error: unknown, key: string): RowError {
  if (!(error instanceof ApiError)) return { code: 'unknown', reason: null }
  return { code: error.code, reason: error.fields?.[key] ?? null }
}

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([name]) => name !== key))
}

export const useSettingsStore = defineStore('settings', {
  state: () => ({
    items: [] as Setting[],
    drafts: {} as Record<string, string>,
    rowErrors: {} as Record<string, RowError>,
    pending: {} as Record<string, boolean>,
    savedKey: null as string | null,
    query: '',
    state: 'idle' as SettingsListState,
    errorCode: null as string | null
  }),
  getters: {
    sections: (state): SettingSection[] => groupSettings(state.items.filter((item) => !isConnectionKey(item.key) && matchesSearch(item, state.query)))
  },
  actions: {
    async load(client: ApiClient = api) {
      this.state = 'loading'
      this.errorCode = null
      try {
        const list = await client.listSettings()
        this.items = list.items
        this.drafts = Object.fromEntries(list.items.map((item) => [item.key, draftOf(item.type, item.value)]))
        this.rowErrors = {}
        this.state = 'ready'
      } catch (error) {
        this.items = []
        this.errorCode = error instanceof ApiError ? error.code : 'unknown'
        this.state = 'error'
      }
    },
    replace(updated: Setting) {
      this.items = this.items.map((item) => (item.key === updated.key ? updated : item))
      this.drafts = { ...this.drafts, [updated.key]: draftOf(updated.type, updated.value) }
    },
    setQuery(query: string) {
      this.query = query
    },
    setDraft(key: string, draft: string) {
      this.drafts = { ...this.drafts, [key]: draft }
      this.rowErrors = without(this.rowErrors, key)
      this.savedKey = null
    },
    localError(key: string): string | null {
      const setting = this.items.find((item) => item.key === key)
      if (!setting || setting.read_only) return null
      const parsed = parseDraft(setting.type, this.drafts[key] ?? '')
      return parsed.ok ? null : parsed.reason
    },
    canSave(key: string): boolean {
      const setting = this.items.find((item) => item.key === key)
      if (!setting || setting.read_only || this.pending[key]) return false
      const draft = this.drafts[key] ?? ''
      return parseDraft(setting.type, draft).ok && isDirty(setting, draft)
    },
    async save(key: string, client: ApiClient = api) {
      const setting = this.items.find((item) => item.key === key)
      if (!setting) return
      const parsed = parseDraft(setting.type, this.drafts[key] ?? '')
      if (!parsed.ok) return
      await this.mutate(key, () => client.updateSetting(key, parsed.value))
    },
    async reset(key: string, client: ApiClient = api) {
      await this.mutate(key, () => client.resetSetting(key))
    },
    async mutate(key: string, call: () => Promise<Setting>) {
      this.pending = { ...this.pending, [key]: true }
      this.rowErrors = without(this.rowErrors, key)
      this.savedKey = null
      try {
        const updated = await call()
        this.items = this.items.map((item) => (item.key === key ? updated : item))
        this.drafts = { ...this.drafts, [key]: draftOf(updated.type, updated.value) }
        this.savedKey = key
      } catch (error) {
        this.rowErrors = { ...this.rowErrors, [key]: rowErrorOf(error, key) }
      } finally {
        this.pending = without(this.pending, key)
      }
    }
  }
})
