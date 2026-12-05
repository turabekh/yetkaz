import { defineStore } from 'pinia'
import { posApi, type PosApi, type PosReturn, type RefundMethod, type ReturnableSale } from '../api/pos'
import { errorCodeOf } from '../i18n/errors'
import { buildReturnPayload, parseReturnQty, refundPreview, stepReturnQty } from '../domain/posReturn'
import { milliToText } from '../domain/quantity'
import { parseCash } from '../domain/pos'
import { usePosStore } from './pos'

export const usePosReturnStore = defineStore('posReturn', {
  state: () => ({
    numberText: '',
    looking: false,
    lookupSeq: 0,
    lookupError: null as string | null,
    sale: null as ReturnableSale | null,
    picked: {} as Record<string, number>,
    qtyTexts: {} as Record<string, string>,
    invalid: {} as Record<string, boolean>,
    refundMethod: 'cash' as RefundMethod,
    reason: '',
    clientId: null as string | null,
    submitting: false,
    errorCode: null as string | null,
    done: null as PosReturn | null
  }),
  getters: {
    refundTotal: (state): number => (state.sale ? refundPreview(state.sale.lines, state.picked) : 0),
    payload: (state) => (state.sale ? buildReturnPayload(state.clientId ?? 'pending', state.sale.id, state.sale.lines, state.picked, state.refundMethod, state.reason) : null),
    canSubmit(): boolean {
      return !this.submitting && this.sale?.status !== 'voided' && this.payload !== null && !Object.values(this.invalid).some(Boolean)
    }
  },
  actions: {
    setNumberText(text: string) {
      this.numberText = text.replace(/\D/g, '').slice(0, 12)
    },
    async lookup(client: PosApi = posApi()) {
      const n = parseCash(this.numberText)
      if (n === null || n < 1) return
      const seq = this.lookupSeq + 1
      this.lookupSeq = seq
      this.looking = true
      this.lookupError = null
      try {
        const sale = await client.saleByNumber(n)
        if (seq !== this.lookupSeq) return
        this.resetForm()
        this.sale = sale
      } catch (error) {
        if (seq !== this.lookupSeq) return
        this.sale = null
        this.lookupError = errorCodeOf(error)
      } finally {
        if (seq === this.lookupSeq) this.looking = false
      }
    },
    resetForm() {
      this.picked = {}
      this.qtyTexts = {}
      this.invalid = {}
      this.refundMethod = 'cash'
      this.reason = ''
      this.clientId = null
      this.errorCode = null
      this.done = null
    },
    setQtyText(lineId: string, text: string) {
      const line = this.sale?.lines.find((item) => item.id === lineId)
      if (!line) return
      this.qtyTexts[lineId] = text
      const milli = parseReturnQty(text, line)
      this.invalid[lineId] = milli === null
      this.picked[lineId] = milli ?? 0
    },
    step(lineId: string, direction: 1 | -1) {
      const line = this.sale?.lines.find((item) => item.id === lineId)
      if (!line) return
      const milli = stepReturnQty(this.picked[lineId] ?? 0, line, direction)
      this.picked[lineId] = milli
      this.qtyTexts[lineId] = milli > 0 ? milliToText(milli) : ''
      this.invalid[lineId] = false
    },
    async submit(client: PosApi = posApi(), newId: () => string = () => crypto.randomUUID()): Promise<boolean> {
      if (!this.canSubmit || !this.sale) return false
      this.clientId ??= newId()
      const payload = buildReturnPayload(this.clientId, this.sale.id, this.sale.lines, this.picked, this.refundMethod, this.reason)
      if (!payload) return false
      const saleNumber = this.sale.number
      this.submitting = true
      this.errorCode = null
      try {
        this.done = await client.createReturn(payload)
        this.clientId = null
        return true
      } catch (error) {
        const code = errorCodeOf(error)
        this.errorCode = code
        if (code === 'sale.return_exceeds') {
          this.numberText = String(saleNumber)
          await this.lookup(client)
          this.errorCode = code
        } else if (code === 'pos.shift_required') {
          await usePosStore().loadShift(client)
        }
        return false
      } finally {
        this.submitting = false
      }
    },
    startOver() {
      this.$reset()
    }
  }
})
