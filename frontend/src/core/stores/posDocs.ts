import { defineStore } from 'pinia'
import { posApi, type PosApi, type Receipt, type ReceiptKind, type ShiftListQuery, type ShiftReport } from '../api/pos'
import { errorCodeOf } from '../i18n/errors'

type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export const usePosDocsStore = defineStore('posDocs', {
  state: () => ({
    receipt: null as Receipt | null,
    receiptState: 'idle' as LoadState,
    receiptError: null as string | null,
    receiptSeq: 0,
    shifts: [] as ShiftReport[],
    shiftsState: 'idle' as LoadState,
    shiftsSeq: 0,
    report: null as ShiftReport | null,
    reportState: 'idle' as LoadState,
    reportError: null as string | null,
    reportSeq: 0
  }),
  actions: {
    async loadReceipt(kind: ReceiptKind, id: string, client: PosApi = posApi()) {
      const seq = ++this.receiptSeq
      this.receiptState = 'loading'
      this.receipt = null
      this.receiptError = null
      try {
        const receipt = await client.receipt(kind, id)
        if (seq !== this.receiptSeq) return
        this.receipt = receipt
        this.receiptState = 'ready'
      } catch (error) {
        if (seq !== this.receiptSeq) return
        this.receiptError = errorCodeOf(error)
        this.receiptState = 'error'
      }
    },
    async loadShifts(query: ShiftListQuery = {}, client: PosApi = posApi()) {
      const seq = ++this.shiftsSeq
      this.shiftsState = 'loading'
      try {
        const items = await client.listShifts(query)
        if (seq !== this.shiftsSeq) return
        this.shifts = items
        this.shiftsState = 'ready'
      } catch {
        if (seq !== this.shiftsSeq) return
        this.shifts = []
        this.shiftsState = 'error'
      }
    },
    async loadReport(id: string, client: PosApi = posApi()) {
      const seq = ++this.reportSeq
      this.reportState = 'loading'
      this.report = null
      this.reportError = null
      try {
        const report = await client.shiftReport(id)
        if (seq !== this.reportSeq) return
        this.report = report
        this.reportState = 'ready'
      } catch (error) {
        if (seq !== this.reportSeq) return
        this.reportError = errorCodeOf(error)
        this.reportState = 'error'
      }
    }
  }
})
