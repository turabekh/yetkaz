import { defineStore } from 'pinia'
import { addressesApi, type Address, type AddressesApi, type AddressInput, type MapsConfig } from '../api/addresses'
import { defaultFirst } from '../domain/address'
import { errorCodeOf } from '../i18n/errors'

export type AddressLoadState = 'idle' | 'loading' | 'ready' | 'error'

function initial() {
  return {
    owner: null as string | null,
    state: 'idle' as AddressLoadState,
    loadError: null as string | null,
    items: [] as Address[],
    pending: null as string | null,
    errorCode: null as string | null,
    maps: null as MapsConfig | null,
    mapsState: 'idle' as AddressLoadState,
    generation: 0,
    loadSeq: 0
  }
}

export const useAddressesStore = defineStore('addresses', {
  state: initial,
  getters: {
    defaultAddress: (state): Address | null => state.items.find((item) => item.is_default) ?? null
  },
  actions: {
    byId(id: string): Address | null {
      return this.items.find((item) => item.id === id) ?? null
    },
    async syncOwner(owner: string | null, client: AddressesApi = addressesApi()) {
      if (owner === this.owner && this.state !== 'idle') return
      if (owner !== this.owner) {
        const generation = this.generation + 1
        const maps = this.maps
        const mapsState = this.mapsState
        this.$reset()
        this.generation = generation
        this.maps = maps
        this.mapsState = mapsState
        this.owner = owner
      }
      if (owner !== null) await this.load(client)
    },
    async load(client: AddressesApi = addressesApi()) {
      if (this.owner === null) return
      const generation = this.generation
      const seq = this.loadSeq + 1
      this.loadSeq = seq
      const stale = () => generation !== this.generation || seq !== this.loadSeq
      this.state = 'loading'
      this.loadError = null
      try {
        const result = await client.list()
        if (stale()) return
        this.items = defaultFirst(result.items)
        this.state = 'ready'
      } catch (error) {
        if (stale()) return
        this.loadError = errorCodeOf(error)
        this.state = 'error'
      }
    },
    async loadMaps(client: AddressesApi = addressesApi()) {
      if (this.mapsState === 'ready' || this.mapsState === 'loading') return
      this.mapsState = 'loading'
      try {
        this.maps = await client.maps()
        this.mapsState = 'ready'
      } catch {
        this.mapsState = 'error'
      }
    },
    async run<T>(key: string, action: () => Promise<T>): Promise<T | null> {
      if (this.owner === null) return null
      if (this.pending !== null) {
        this.errorCode = 'address.busy'
        return null
      }
      const generation = this.generation
      this.pending = key
      this.errorCode = null
      try {
        const result = await action()
        return generation === this.generation ? result : null
      } catch (error) {
        if (generation === this.generation) this.errorCode = errorCodeOf(error)
        return null
      } finally {
        if (generation === this.generation) this.pending = null
      }
    },
    async save(id: string | null, input: AddressInput, client: AddressesApi = addressesApi()): Promise<Address | null> {
      const saved = await this.run('save', () => (id ? client.update(id, input) : client.create(input)))
      if (saved) await this.load(client)
      return saved
    },
    async setDefault(id: string, client: AddressesApi = addressesApi()): Promise<boolean> {
      const saved = await this.run(`default:${id}`, () => client.setDefault(id))
      if (!saved) return false
      this.items = defaultFirst(this.items.map((item) => ({ ...item, is_default: item.id === id })))
      return true
    },
    async remove(id: string, client: AddressesApi = addressesApi()): Promise<boolean> {
      const done = await this.run(`delete:${id}`, async () => {
        await client.remove(id)
        return true
      })
      if (!done) return false
      await this.load(client)
      return true
    },
    clearError() {
      this.errorCode = null
    },
    resetForSession() {
      const generation = this.generation + 1
      this.$reset()
      this.generation = generation
    }
  }
})
