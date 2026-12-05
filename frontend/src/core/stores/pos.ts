import { defineStore } from 'pinia'
import { posApi, type PosApi, type PosPayment, type PosPaymentMode, type PosSale, type Shift } from '../api/pos'
import { errorCodeOf } from '../i18n/errors'
import { buildPayments, cashPartOf, changeFor, digitsOnly, parseCash, splitParts, type SplitEntry } from '../domain/pos'
import { qtyText } from '../domain/quickSell'
import { usePosCartStore } from './quickSell'

type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export const usePosStore = defineStore('pos', {
  state: () => ({
    shift: null as Shift | null,
    shiftState: 'idle' as LoadState,
    loadSeq: 0,
    openingText: '',
    opening: false,
    mode: 'cash' as PosPaymentMode,
    split: { side: 'cash', amount: null } as SplitEntry,
    tenderedText: '',
    clientId: null as string | null,
    submitting: false,
    completed: null as PosSale | null,
    replayed: false,
    errorCode: null as string | null,
    closingText: '',
    note: '',
    closing: false,
    closed: null as Shift | null
  }),
  getters: {
    total: (): number => usePosCartStore().total,
    splitAmounts(): { cash: number | null; card: number | null } {
      return splitParts(this.total, this.split)
    },
    cashPart(): number {
      return cashPartOf(this.mode, this.total, this.split)
    },
    tendered: (state): number | null => parseCash(state.tenderedText),
    change(): number | null {
      return changeFor(this.tendered, this.cashPart)
    },
    payments(): PosPayment[] | null {
      return buildPayments(this.mode, this.total, this.split)
    },
    splitMismatch(): boolean {
      return this.mode === 'split' && this.split.amount !== null && this.payments === null
    },
    canPay(): boolean {
      const cart = usePosCartStore()
      const tenderedOk = this.tendered === null || this.cashPart === 0 || this.tendered >= this.cashPart
      return !!this.shift && cart.lines.length > 0 && !cart.needsWeight && !cart.scanning && !this.submitting && this.payments !== null && tenderedOk
    }
  },
  actions: {
    async loadShift(client: PosApi = posApi()) {
      const seq = this.loadSeq + 1
      this.loadSeq = seq
      this.shiftState = 'loading'
      try {
        const shift = await client.currentShift()
        if (seq !== this.loadSeq) return
        this.shift = shift
        this.shiftState = 'ready'
      } catch {
        if (seq !== this.loadSeq) return
        this.shiftState = 'error'
      }
    },
    setOpeningText(text: string) {
      this.openingText = digitsOnly(text)
    },
    async openShift(client: PosApi = posApi()): Promise<boolean> {
      const amount = parseCash(this.openingText)
      if (amount === null || this.opening) return false
      this.opening = true
      this.errorCode = null
      this.loadSeq += 1
      try {
        this.shift = await client.openShift(amount)
        this.shiftState = 'ready'
        this.openingText = ''
        this.closed = null
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        if (this.errorCode === 'pos.shift_already_open') await this.loadShift(client)
        return false
      } finally {
        this.opening = false
      }
    },
    setMode(mode: PosPaymentMode) {
      this.mode = mode
      if (mode !== 'cash' && mode !== 'split') this.tenderedText = ''
    },
    setSplit(side: 'cash' | 'card', text: string) {
      const digits = digitsOnly(text)
      this.split = { side, amount: digits ? parseCash(digits) : null }
    },
    setTendered(text: string) {
      this.tenderedText = digitsOnly(text)
    },
    async complete(client: PosApi = posApi(), newId: () => string = () => crypto.randomUUID()): Promise<boolean> {
      const payments = this.payments
      if (!this.canPay || !payments) return false
      const cart = usePosCartStore()
      this.clientId ??= newId()
      this.submitting = true
      this.errorCode = null
      try {
        const tendered = this.cashPart > 0 ? this.tendered : null
        const result = await client.completeSale({
          client_id: this.clientId,
          lines: cart.lines.map((line) => ({ product_id: line.product.id, qty: qtyText(line.qtyMilli) })),
          payments,
          ...(tendered !== null ? { cash_tendered: tendered } : {})
        })
        this.completed = result.sale
        this.replayed = result.replayed || result.sale.total !== this.total
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        if (this.errorCode === 'pos.shift_required') {
          this.shift = null
          this.loadSeq += 1
          this.shiftState = 'ready'
        }
        return false
      } finally {
        this.submitting = false
      }
    },
    newSale() {
      usePosCartStore().newSale()
      this.mode = 'cash'
      this.split = { side: 'cash', amount: null }
      this.tenderedText = ''
      this.clientId = null
      this.completed = null
      this.replayed = false
      this.errorCode = null
    },
    setClosingText(text: string) {
      this.closingText = digitsOnly(text)
    },
    async closeShift(client: PosApi = posApi()): Promise<boolean> {
      const amount = parseCash(this.closingText)
      const shift = this.shift
      if (amount === null || !shift || this.closing) return false
      this.closing = true
      this.errorCode = null
      try {
        const note = this.note.trim()
        const closed = await client.closeShift(shift.id, amount, note ? note : null)
        this.loadSeq += 1
        this.closed = closed
        this.shift = null
        this.closingText = ''
        this.note = ''
        return true
      } catch (error) {
        this.errorCode = errorCodeOf(error)
        if (this.errorCode === 'pos.shift_closed' || this.errorCode === 'pos.shift_not_found') await this.loadShift(client)
        return false
      } finally {
        this.closing = false
      }
    }
  }
})
