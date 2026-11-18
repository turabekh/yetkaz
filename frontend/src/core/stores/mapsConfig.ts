import { defineStore } from 'pinia'
import { addressesApi, type AddressesApi, type MapsConfig } from '../api/addresses'

export const useMapsConfigStore = defineStore('mapsConfig', {
  state: () => ({
    config: null as MapsConfig | null,
    state: 'idle' as 'idle' | 'loading' | 'ready' | 'error'
  }),
  actions: {
    async load(client: AddressesApi = addressesApi()) {
      if (this.state === 'ready' || this.state === 'loading') return
      this.state = 'loading'
      try {
        this.config = await client.maps()
        this.state = 'ready'
      } catch {
        this.state = 'error'
      }
    }
  }
})
