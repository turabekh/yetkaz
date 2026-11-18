import { defineStore } from 'pinia'
import { api, type ApiClient } from '../api/client'
import { flagKeys, type FlagKey } from '../flags/keys'

export type FlagsLoadState = 'idle' | 'loading' | 'ready' | 'error'

function knownOnly(values: Record<string, unknown>): Partial<Record<FlagKey, boolean>> {
  return Object.fromEntries(flagKeys.filter((key) => values[key] === true || values[key] === false).map((key) => [key, values[key]]))
}

export const useFlagsStore = defineStore('flags', {
  state: () => ({
    values: {} as Partial<Record<FlagKey, boolean>>,
    state: 'idle' as FlagsLoadState
  }),
  actions: {
    on(key: FlagKey): boolean {
      return this.values[key] === true
    },
    async load(client: ApiClient = api) {
      this.state = 'loading'
      try {
        const response = await client.publicFlags()
        this.values = knownOnly(response.flags)
        this.state = 'ready'
      } catch {
        this.values = {}
        this.state = 'error'
      }
    },
    apply(key: string, enabled: boolean) {
      if (!(flagKeys as readonly string[]).includes(key)) return
      this.values = { ...this.values, [key]: enabled }
    }
  }
})
