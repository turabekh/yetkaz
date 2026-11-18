import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { AdminFlag } from '../api/types'
import { useFlagsStore } from './flags'

export type AdminFlagsListState = 'idle' | 'loading' | 'ready' | 'error'

function without<T>(record: Record<string, T>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([name]) => name !== key))
}

function codeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : 'unknown'
}

export const useAdminFlagsStore = defineStore('adminFlags', {
  state: () => ({
    items: [] as AdminFlag[],
    rowErrors: {} as Record<string, string>,
    pending: {} as Record<string, boolean>,
    savedKey: null as string | null,
    state: 'idle' as AdminFlagsListState,
    errorCode: null as string | null
  }),
  actions: {
    async load(client: ApiClient = api) {
      this.state = 'loading'
      this.errorCode = null
      try {
        const list = await client.listAdminFlags()
        this.items = list.items
        this.rowErrors = {}
        this.state = 'ready'
      } catch (error) {
        this.items = []
        this.errorCode = codeOf(error)
        this.state = 'error'
      }
    },
    async toggle(key: string, enabled: boolean, client: ApiClient = api) {
      await this.mutate(key, () => client.updateFlag(key, enabled))
    },
    async reset(key: string, client: ApiClient = api) {
      await this.mutate(key, () => client.resetFlag(key))
    },
    async mutate(key: string, call: () => Promise<AdminFlag>) {
      if (this.pending[key]) return
      this.pending = { ...this.pending, [key]: true }
      this.rowErrors = without(this.rowErrors, key)
      this.savedKey = null
      try {
        const updated = await call()
        this.items = this.items.map((item) => (item.key === key ? updated : item))
        useFlagsStore().apply(updated.key, updated.enabled)
        this.savedKey = key
      } catch (error) {
        this.rowErrors = { ...this.rowErrors, [key]: codeOf(error) }
      } finally {
        this.pending = without(this.pending, key)
      }
    }
  }
})
