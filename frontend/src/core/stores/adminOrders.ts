import { defineStore } from 'pinia'
import {
  adminOrdersApi,
  type AdminOrderDetail,
  type AdminOrderRow,
  type AdminOrderStatus,
  type AdminOrdersApi,
  type OrderEventKind,
  type PaymentStatus,
  type YandexAssignInput,
  type YandexEstimate
} from '../api/adminOrders'
import type { ApprovalDecision, PaymentMethod } from '../api/orders'
import { presetRange, type RangePreset } from '../domain/reportRange'
import { normalizeReason, reasonValid } from '../domain/adminOrders'
import type { OrdersRouteFilters } from '../domain/dashboard'
import { errorCodeOf } from '../i18n/errors'
import { courierApi, type CourierApi, type CourierOption, type Delivery, type ProblemReason } from '../api/courier'
import { collectsCash, parseCash, problemNoteMax } from '../domain/courier'
import { paymentsApi, type PaymentsApi, type RefundMethod } from '../api/payments'
import { parseRefundAmount, refundNoteMax } from '../domain/orderCancel'
import { externalIdMax, parseYandexFee, trackingUrlProblem } from '../domain/yandex'
import { ApiError } from '../api/errors'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'
export type DeliveryActionKind = 'picked_up' | 'delivered' | 'problem' | 'void_payment' | 'refund'
export type OutsideActionKind = 'assign_outside'
export type YandexActionKind = 'yandex_assign' | 'yandex_picked_up' | 'yandex_delivered' | 'yandex_failed'
export type YandexMode = 'unknown' | 'manual' | 'api'
export const adminOrdersPageSize = 50

export const useAdminOrdersStore = defineStore('adminOrders', {
  state: () => ({
    statuses: [] as AdminOrderStatus[],
    preset: null as RangePreset | null,
    from: null as string | null,
    to: null as string | null,
    q: '',
    source: null as string | null,
    paymentMethod: null as PaymentMethod | null,
    paymentStatus: null as PaymentStatus | null,
    items: [] as AdminOrderRow[],
    counts: {} as Partial<Record<AdminOrderStatus, number>>,
    nextCursor: null as string | null,
    state: 'idle' as LoadState,
    errorCode: null as string | null,
    seq: 0,
    loadingMore: false,
    moreFailed: false
  }),
  actions: {
    refreshRange(now: Date) {
      if (!this.preset) return
      const range = presetRange(this.preset, now)
      this.from = range.from
      this.to = range.to
    },
    query(cursor: string | null) {
      return {
        statuses: this.statuses,
        from: this.from,
        to: this.to,
        q: this.q,
        source: this.source,
        paymentMethod: this.paymentMethod,
        paymentStatus: this.paymentStatus,
        limit: adminOrdersPageSize,
        cursor
      }
    },
    async load(client: AdminOrdersApi = adminOrdersApi(), now: Date = new Date()) {
      this.refreshRange(now)
      const seq = this.seq + 1
      this.seq = seq
      this.state = 'loading'
      this.errorCode = null
      this.moreFailed = false
      try {
        const page = await client.list(this.query(null))
        if (seq !== this.seq) return
        this.items = page.items
        this.counts = page.counts_by_status
        this.nextCursor = page.next_cursor
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.seq) return
        this.items = []
        this.nextCursor = null
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    async loadMore(client: AdminOrdersApi = adminOrdersApi()) {
      if (this.nextCursor === null || this.loadingMore) return
      const seq = this.seq
      this.loadingMore = true
      this.moreFailed = false
      try {
        const page = await client.list(this.query(this.nextCursor))
        if (seq !== this.seq) return
        this.items.push(...page.items)
        this.nextCursor = page.next_cursor
      } catch {
        if (seq === this.seq) this.moreFailed = true
      } finally {
        this.loadingMore = false
      }
    },
    toggleStatus(status: AdminOrderStatus, client?: AdminOrdersApi) {
      this.statuses = this.statuses.includes(status) ? this.statuses.filter((item) => item !== status) : [...this.statuses, status]
      return this.load(client)
    },
    clearStatuses(client?: AdminOrdersApi) {
      this.statuses = []
      return this.load(client)
    },
    setPreset(preset: RangePreset | null, client?: AdminOrdersApi, now: Date = new Date()) {
      this.preset = preset
      if (!preset) {
        this.from = null
        this.to = null
      }
      return this.load(client, now)
    },
    applyRouteFilters(filters: OrdersRouteFilters) {
      this.statuses = filters.statuses
      this.preset = null
      this.from = filters.from
      this.to = filters.to
      this.q = ''
      this.source = filters.source
      this.paymentMethod = filters.paymentMethod
      this.paymentStatus = null
    },
    setSearch(q: string, client?: AdminOrdersApi) {
      this.q = q
      return this.load(client)
    },
    setSource(source: string | null, client?: AdminOrdersApi) {
      this.source = source
      return this.load(client)
    },
    setPaymentMethod(method: PaymentMethod | null, client?: AdminOrdersApi) {
      this.paymentMethod = method
      return this.load(client)
    },
    setPaymentStatus(status: PaymentStatus | null, client?: AdminOrdersApi) {
      this.paymentStatus = status
      return this.load(client)
    }
  }
})

export const useAdminOrderStore = defineStore('adminOrder', {
  state: () => ({
    orderId: null as string | null,
    order: null as AdminOrderDetail | null,
    state: 'idle' as LoadState,
    errorCode: null as string | null,
    pending: false,
    pendingAction: null as OrderEventKind | 'override' | 'assign' | OutsideActionKind | DeliveryActionKind | YandexActionKind | ApprovalDecision | null,
    actionErrorCode: null as string | null,
    actionFields: null as Record<string, string> | null,
    actionDone: false,
    couriers: [] as CourierOption[],
    couriersState: 'idle' as LoadState,
    couriersSeq: 0,
    yandexMode: 'unknown' as YandexMode,
    estimate: null as YandexEstimate | null,
    estimateState: 'idle' as LoadState,
    estimateErrorCode: null as string | null,
    estimateFields: null as Record<string, string> | null,
    estimateSeq: 0
  }),
  actions: {
    async load(id: string, client: AdminOrdersApi = adminOrdersApi()) {
      this.orderId = id
      this.resetYandex()
      this.order = null
      this.state = 'loading'
      this.errorCode = null
      this.actionErrorCode = null
      this.actionDone = false
      try {
        const order = await client.get(id)
        if (this.orderId !== id) return
        this.order = order
        this.state = 'ready'
      } catch (error) {
        if (this.orderId !== id) return
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    async refresh(client: AdminOrdersApi = adminOrdersApi()) {
      const id = this.orderId
      if (!id) return
      try {
        const order = await client.get(id)
        if (this.orderId === id) this.order = order
      } catch {
        return
      }
    },
    async run(kind: OrderEventKind | 'override' | 'assign' | OutsideActionKind | YandexActionKind | ApprovalDecision, action: (id: string) => Promise<AdminOrderDetail>, client: AdminOrdersApi): Promise<boolean> {
      const id = this.orderId
      if (!id || this.pending) return false
      this.pending = true
      this.pendingAction = kind
      this.actionErrorCode = null
      this.actionFields = null
      this.actionDone = false
      try {
        const order = await action(id)
        if (this.orderId === id) this.order = order
        this.actionDone = true
        return true
      } catch (error) {
        this.actionErrorCode = errorCodeOf(error)
        this.actionFields = error instanceof ApiError ? error.fields : null
        await this.refresh(client)
        return false
      } finally {
        this.pending = false
        this.pendingAction = null
      }
    },
    async loadCouriers(client: AdminOrdersApi = adminOrdersApi()) {
      const seq = this.couriersSeq + 1
      this.couriersSeq = seq
      this.couriersState = 'loading'
      try {
        const page = await client.couriers()
        if (seq !== this.couriersSeq) return
        this.couriers = page.items
        this.couriersState = 'ready'
      } catch {
        if (seq !== this.couriersSeq) return
        this.couriers = []
        this.couriersState = 'error'
      }
    },
    async assign(courierId: string, client: AdminOrdersApi = adminOrdersApi()) {
      if (!courierId) return false
      const ok = await this.run('assign', (id) => client.assign(id, courierId), client)
      if (ok) void this.loadCouriers(client)
      return ok
    },
    assignOutside(name: string, phone: string, client: AdminOrdersApi = adminOrdersApi()) {
      const cleanName = name.trim()
      const cleanPhone = phone.trim()
      if (!cleanName || !cleanPhone) {
        this.actionErrorCode = 'delivery.outside_invalid'
        this.actionFields = cleanName ? { phone: 'invalid' } : { name: 'length' }
        return Promise.resolve(false)
      }
      return this.run('assign_outside', (id) => client.assignOutside(id, cleanName, cleanPhone), client)
    },
    assignYandex(trackingUrl: string, externalId: string, feeText: string, client: AdminOrdersApi = adminOrdersApi()) {
      const problem = trackingUrlProblem(trackingUrl)
      const fee = parseYandexFee(feeText)
      const ref = externalId.trim()
      const invalid = problem !== null || fee === 'invalid' || ref.length > externalIdMax
      if (invalid) {
        this.actionErrorCode = 'delivery.tracking_invalid'
        this.actionFields = problem !== null ? { tracking_url: problem } : fee === 'invalid' ? { fee: 'invalid' } : { external_id: 'length' }
        return Promise.resolve(false)
      }
      const input: YandexAssignInput = { tracking_url: trackingUrl.trim() }
      if (ref) input.external_id = ref
      if (fee !== null) input.fee = fee
      return this.run('yandex_assign', (id) => client.assignYandex(id, input), client)
    },
    resetYandex() {
      this.yandexMode = 'unknown'
      this.estimate = null
      this.estimateState = 'idle'
      this.estimateErrorCode = null
      this.estimateFields = null
      this.estimateSeq += 1
    },
    async estimateYandex(client: AdminOrdersApi = adminOrdersApi()) {
      const id = this.orderId
      if (!id) return
      const seq = this.estimateSeq + 1
      this.estimateSeq = seq
      this.estimateState = 'loading'
      this.estimateErrorCode = null
      this.estimateFields = null
      try {
        const estimate = await client.estimateYandex(id)
        if (seq !== this.estimateSeq || this.orderId !== id) return
        this.estimate = estimate
        this.estimateState = 'ready'
        this.yandexMode = 'api'
      } catch (error) {
        if (seq !== this.estimateSeq || this.orderId !== id) return
        const code = errorCodeOf(error)
        this.estimate = null
        if (code === 'delivery.yandex_api_unavailable' && this.yandexMode !== 'api') {
          this.yandexMode = 'manual'
          this.estimateState = 'idle'
          return
        }
        if (this.yandexMode === 'unknown') this.yandexMode = 'api'
        this.estimateErrorCode = code
        this.estimateFields = error instanceof ApiError ? error.fields : null
        this.estimateState = 'error'
      }
    },
    callYandex(client: AdminOrdersApi = adminOrdersApi()) {
      return this.run('yandex_assign', (id) => client.assignYandex(id, {}), client)
    },
    yandexPickedUp(client: AdminOrdersApi = adminOrdersApi()) {
      return this.run('yandex_picked_up', (id) => client.yandexStep(id, 'picked-up'), client)
    },
    yandexDelivered(client: AdminOrdersApi = adminOrdersApi()) {
      return this.run('yandex_delivered', (id) => client.yandexStep(id, 'delivered'), client)
    },
    yandexFailed(reason: ProblemReason, note: string, client: AdminOrdersApi = adminOrdersApi()) {
      const cleaned = note.trim().slice(0, problemNoteMax) || null
      return this.run('yandex_failed', (id) => client.yandexFailed(id, reason, cleaned), client)
    },
    answer(requestId: string, decision: ApprovalDecision, note: string = '', client: AdminOrdersApi = adminOrdersApi()) {
      const cleaned = normalizeReason(note) || null
      return this.run(decision, (id) => client.answer(id, requestId, decision, cleaned), client)
    },
    transition(event: OrderEventKind, reason: string | null = null, client: AdminOrdersApi = adminOrdersApi()) {
      const cleaned = reason === null ? null : normalizeReason(reason) || null
      return this.run(event, (id) => client.transition(id, event, cleaned), client)
    },
    override(toStatus: AdminOrderStatus, reason: string, client: AdminOrdersApi = adminOrdersApi()) {
      if (!reasonValid(reason)) {
        this.actionErrorCode = 'order.reason_required'
        return Promise.resolve(false)
      }
      return this.run('override', (id) => client.override(id, toStatus, normalizeReason(reason)), client)
    },
    async deliveryAction(kind: DeliveryActionKind, action: () => Promise<unknown>, client: AdminOrdersApi): Promise<boolean> {
      const id = this.orderId
      if (!id || this.pending) return false
      this.pending = true
      this.pendingAction = kind
      this.actionErrorCode = null
      this.actionDone = false
      try {
        await action()
        if (this.orderId !== id) return false
        await this.refresh(client)
        this.actionDone = true
        return true
      } catch (error) {
        if (this.orderId !== id) return false
        this.actionErrorCode = errorCodeOf(error)
        await this.refresh(client)
        return false
      } finally {
        this.pending = false
        this.pendingAction = null
      }
    },
    pickedUpOnBehalf(deliveryId: string, courier: CourierApi = courierApi(), client: AdminOrdersApi = adminOrdersApi()) {
      return this.deliveryAction('picked_up', () => courier.pickedUp(deliveryId), client)
    },
    deliveredOnBehalf(delivery: Delivery, cashText: string, courier: CourierApi = courierApi(), client: AdminOrdersApi = adminOrdersApi()) {
      let cash: number | null = null
      if (collectsCash(delivery)) {
        cash = parseCash(cashText)
        if (cash === null) {
          this.actionErrorCode = 'delivery.cash_invalid'
          return Promise.resolve(false)
        }
      }
      return this.deliveryAction('delivered', () => courier.delivered(delivery.id, cash), client)
    },
    voidPayment(paymentId: string, reason: string, payments: PaymentsApi = paymentsApi(), client: AdminOrdersApi = adminOrdersApi()) {
      if (!reasonValid(reason)) {
        this.actionErrorCode = 'order.reason_required'
        return Promise.resolve(false)
      }
      return this.deliveryAction('void_payment', () => payments.void(paymentId, normalizeReason(reason)), client)
    },
    refund(amountText: string, method: RefundMethod, note: string, payments: PaymentsApi = paymentsApi(), client: AdminOrdersApi = adminOrdersApi()) {
      const id = this.orderId
      const amount = parseRefundAmount(amountText, this.order?.refund_due ?? 0)
      if (!id || amount === null) {
        this.actionErrorCode = 'payment.refund_amount_invalid'
        return Promise.resolve(false)
      }
      const cleaned = note.trim().slice(0, refundNoteMax) || null
      return this.deliveryAction('refund', () => payments.refund(id, amount, method, cleaned), client)
    },
    problemOnBehalf(deliveryId: string, reason: ProblemReason, note: string, courier: CourierApi = courierApi(), client: AdminOrdersApi = adminOrdersApi()) {
      const cleaned = note.trim().slice(0, problemNoteMax) || null
      return this.deliveryAction('problem', () => courier.problem(deliveryId, reason, cleaned), client)
    }
  }
})
