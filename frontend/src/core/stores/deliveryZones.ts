import { defineStore } from 'pinia'
import { ApiError } from '../api/client'
import { deliveryApi, type DeliveryApi, type DeliveryZone, type DeliveryZoneInput } from '../api/delivery'
import type { FieldErrors } from '../api/types'

export type ZoneListState = 'idle' | 'loading' | 'ready' | 'error'

export interface ZoneActionError {
  code: string
  fields: FieldErrors | null
}

function errorOf(error: unknown): ZoneActionError {
  return error instanceof ApiError ? { code: error.code, fields: error.fields } : { code: 'unknown', fields: null }
}

function byName(items: DeliveryZone[]): DeliveryZone[] {
  return [...items].sort((a, b) => a.name.localeCompare(b.name))
}

export const useDeliveryZonesStore = defineStore('deliveryZones', {
  state: () => ({
    items: [] as DeliveryZone[],
    state: 'idle' as ZoneListState,
    errorCode: null as string | null,
    pending: false,
    actionError: null as ZoneActionError | null
  }),
  actions: {
    async load(client: DeliveryApi = deliveryApi()) {
      this.state = 'loading'
      this.errorCode = null
      try {
        const result = await client.listZones()
        this.items = byName(result.items)
        this.state = 'ready'
      } catch (error) {
        this.errorCode = errorOf(error).code
        this.state = 'error'
      }
    },
    async save(id: string | null, input: DeliveryZoneInput, client: DeliveryApi = deliveryApi()): Promise<boolean> {
      if (this.pending) return false
      this.pending = true
      this.actionError = null
      try {
        const zone = id === null ? await client.createZone(input) : await client.updateZone(id, input)
        this.items = byName([...this.items.filter((item) => item.id !== zone.id), zone])
        return true
      } catch (error) {
        this.actionError = errorOf(error)
        return false
      } finally {
        this.pending = false
      }
    },
    async remove(id: string, client: DeliveryApi = deliveryApi()): Promise<boolean> {
      if (this.pending) return false
      this.pending = true
      this.actionError = null
      try {
        await client.removeZone(id)
        this.items = this.items.filter((item) => item.id !== id)
        return true
      } catch (error) {
        this.actionError = errorOf(error)
        return false
      } finally {
        this.pending = false
      }
    },
    setActionError(error: ZoneActionError | null) {
      this.actionError = error
    }
  }
})
