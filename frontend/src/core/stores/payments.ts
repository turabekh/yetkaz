import { defineStore } from 'pinia'
import { paymentsApi, type AwaitingTransfer, type CashReport, type PaymentsApi } from '../api/payments'
import { parseCash } from '../domain/courier'
import { normalizeReason } from '../domain/adminOrders'
import { noteValid, storeDay, transferAmountReady } from '../domain/payments'
import { errorCodeOf } from '../i18n/errors'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'

export const usePaymentsStore = defineStore('payments', {
  state: () => ({
    transfers: [] as AwaitingTransfer[],
    transfersState: 'idle' as LoadState,
    transfersSeq: 0,
    day: '',
    report: null as CashReport | null,
    reportState: 'idle' as LoadState,
    reportErrorCode: null as string | null,
    reportSeq: 0,
    generation: 0,
    pendingId: null as string | null,
    actionErrorCode: null as string | null,
    actionErrorId: null as string | null,
    doneId: null as string | null,
    dueChanged: null as { id: string; amount: number } | null
  }),
  actions: {
    resetForSession() {
      const generation = this.generation + 1
      const transfersSeq = this.transfersSeq + 1
      const reportSeq = this.reportSeq + 1
      this.$reset()
      this.generation = generation
      this.transfersSeq = transfersSeq
      this.reportSeq = reportSeq
    },
    async loadTransfers(client: PaymentsApi = paymentsApi()) {
      const seq = this.transfersSeq + 1
      this.transfersSeq = seq
      if (this.transfersState !== 'ready') this.transfersState = 'loading'
      try {
        const page = await client.awaiting()
        if (seq !== this.transfersSeq) return
        this.transfers = page.items
        this.transfersState = 'ready'
      } catch {
        if (seq !== this.transfersSeq) return
        if (this.transfersState !== 'ready') this.transfersState = 'error'
      }
    },
    async loadReport(requested: string | null = null, client: PaymentsApi = paymentsApi()) {
      const day = requested ?? (this.day || storeDay(new Date()))
      const seq = this.reportSeq + 1
      this.reportSeq = seq
      if (day !== this.day) this.report = null
      this.day = day
      this.reportState = 'loading'
      this.reportErrorCode = null
      try {
        const report = await client.cashReport(day)
        if (seq !== this.reportSeq) return
        this.report = report
        this.reportState = 'ready'
      } catch (error) {
        if (seq !== this.reportSeq) return
        this.report = null
        this.reportErrorCode = errorCodeOf(error)
        this.reportState = 'error'
      }
    },
    async act<T>(id: string, action: () => Promise<T>, apply: (result: T) => void, after: () => Promise<void>): Promise<boolean> {
      if (this.pendingId) return false
      const generation = this.generation
      this.pendingId = id
      this.actionErrorCode = null
      this.actionErrorId = null
      this.doneId = null
      try {
        const result = await action()
        if (generation !== this.generation) return false
        apply(result)
        this.doneId = id
        void after()
        return true
      } catch (error) {
        if (generation !== this.generation) return false
        this.actionErrorCode = errorCodeOf(error)
        this.actionErrorId = id
        void after()
        return false
      } finally {
        if (generation === this.generation) this.pendingId = null
      }
    },
    fail(id: string, code: string) {
      this.actionErrorCode = code
      this.actionErrorId = id
      this.dueChanged = null
      return Promise.resolve(false)
    },
    clearActionError() {
      this.actionErrorCode = null
      this.actionErrorId = null
      this.dueChanged = null
      this.doneId = null
    },
    async markReceived(row: AwaitingTransfer, amountText: string, note: string, client: PaymentsApi = paymentsApi()) {
      const amount = parseCash(amountText)
      const cleaned = normalizeReason(note)
      if (amount === null || amount <= 0) return this.fail(row.order_id, 'payment.amount_invalid')
      if (!transferAmountReady(amount, row.amount_due, cleaned)) return this.fail(row.order_id, 'payment.amount_mismatch')
      this.dueChanged = null
      const generation = this.generation
      const done = await this.act(row.order_id, () => client.markTransfer(row.order_id, amount, cleaned || null), () => {
        this.transfersSeq += 1
        this.transfers = this.transfers.filter((item) => item.order_id !== row.order_id)
      }, () => Promise.resolve())
      if (generation !== this.generation) return done
      if (done || this.actionErrorCode !== 'payment.amount_mismatch') {
        void this.loadTransfers(client)
        return done
      }
      await this.loadTransfers(client)
      if (generation !== this.generation) return false
      const fresh = this.transfers.find((item) => item.order_id === row.order_id)
      if (fresh) {
        this.dueChanged = { id: row.order_id, amount: fresh.amount_due }
        this.actionErrorCode = null
      }
      else this.actionErrorCode = 'payment.already_paid'
      return false
    },
    confirmHandover(courierId: string, receivedText: string, note: string, client: PaymentsApi = paymentsApi()) {
      const received = parseCash(receivedText)
      if (received === null) return this.fail(courierId, 'cash.received_invalid')
      const cleaned = normalizeReason(note)
      if (cleaned && !noteValid(cleaned)) return this.fail(courierId, 'cash.note_invalid')
      const day = this.day
      return this.act(courierId, () => client.handover(courierId, day, received, cleaned || null), (line) => {
        if (this.report && this.day === day) {
          this.reportSeq += 1
          this.report = { ...this.report, items: this.report.items.map((item) => (item.courier.id === courierId ? line : item)) }
        }
      }, () => this.loadReport(day, client))
    }
  }
})
