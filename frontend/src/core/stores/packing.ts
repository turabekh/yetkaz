import { defineStore } from 'pinia'
import { packingApi, type PackingApi, type PackingSlip } from '../api/picking'
import { ApiError } from '../api/errors'
import { errorCodeOf } from '../i18n/errors'
import { clampBags, unresolvedIds } from '../domain/packing'

export type SlipState = 'idle' | 'loading' | 'ready' | 'error'

export const usePackingStore = defineStore('packing', {
  state: () => ({
    slip: null as PackingSlip | null,
    slipState: 'idle' as SlipState,
    slipError: null as string | null,
    packing: false,
    packError: null as string | null,
    unresolved: [] as string[],
    slipSeq: 0,
    packSeq: 0
  }),
  actions: {
    async pack(orderId: string, bags: number, client: PackingApi = packingApi()): Promise<PackingSlip | null> {
      if (this.packing) return null
      this.packSeq += 1
      const seq = this.packSeq
      this.packing = true
      this.packError = null
      this.unresolved = []
      try {
        const slip = await client.pack(orderId, clampBags(bags))
        if (seq !== this.packSeq) return null
        this.slip = slip
        this.slipState = 'ready'
        return slip
      } catch (error) {
        if (seq !== this.packSeq) return null
        this.packError = errorCodeOf(error)
        if (error instanceof ApiError && error.code === 'picking.lines_unresolved') this.unresolved = unresolvedIds(error.fields)
        return null
      } finally {
        if (seq === this.packSeq) this.packing = false
      }
    },
    async loadSlip(orderId: string, client: PackingApi = packingApi()) {
      this.slipSeq += 1
      const seq = this.slipSeq
      if (this.slip?.id !== orderId) this.slip = null
      this.slipState = 'loading'
      this.slipError = null
      try {
        const slip = await client.slip(orderId)
        if (seq !== this.slipSeq) return
        this.slip = slip
        this.slipState = 'ready'
      } catch (error) {
        if (seq !== this.slipSeq) return
        this.slipError = errorCodeOf(error)
        this.slipState = 'error'
      }
    },
    clearPack() {
      this.packSeq += 1
      this.packing = false
      this.packError = null
      this.unresolved = []
    },
    resetForSession() {
      const slipSeq = this.slipSeq + 1
      const packSeq = this.packSeq + 1
      this.$reset()
      this.slipSeq = slipSeq
      this.packSeq = packSeq
    }
  }
})
