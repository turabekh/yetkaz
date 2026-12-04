import { defineStore } from 'pinia'
import { ApiError } from '../api/errors'
import { ordersApi, type CheckoutOptions, type Order, type PaymentMethod, type OrdersApi } from '../api/orders'
import { cartSignature, defaultForm, newTotalsOf, orderSignature, placePayload, problemLinesOf, type NewTotals } from '../domain/orders'
import { errorCodeOf } from '../i18n/errors'
import { useBuyAgainStore } from './buyAgain'
import { useCartStore } from './cart'

export type CheckoutLoadState = 'idle' | 'loading' | 'ready' | 'error'

function initial() {
  return {
    state: 'idle' as CheckoutLoadState,
    options: null as CheckoutOptions | null,
    form: defaultForm(),
    clientId: null as string | null,
    pending: false,
    errorCode: null as string | null,
    minTotal: null as number | null,
    newTotals: null as NewTotals | null,
    problemLines: [] as string[],
    problemSignature: null as string | null,
    attemptSignature: null as string | null,
    seq: 0,
    generation: 0,
    prepaymentRequired: false,
    clickUnavailable: false,
    paymeUnavailable: false
  }
}

function prepaidFallback(options: CheckoutOptions): PaymentMethod {
  if (options.transfer_card) return 'transfer'
  if (options.click_available === true) return 'click'
  if (options.payme_available === true) return 'payme'
  return 'transfer'
}

export const useCheckoutStore = defineStore('checkout', {
  state: initial,
  actions: {
    async load(client: OrdersApi = ordersApi()) {
      const seq = this.seq + 1
      this.seq = seq
      this.state = 'loading'
      try {
        const options = await client.options()
        if (seq !== this.seq) return
        this.options = options
        if (this.form.addressId === null) this.form.addressId = options.default_address?.id ?? null
        if (this.form.payment === 'transfer' && !options.transfer_card) this.form.payment = 'cash'
        if (this.form.payment === 'click' && options.click_available !== true) this.form.payment = this.prepaymentRequired && options.transfer_card ? 'transfer' : 'cash'
        if (this.form.payment === 'payme' && options.payme_available !== true) this.form.payment = this.prepaymentRequired ? prepaidFallback(options) : 'cash'
        this.state = 'ready'
      } catch {
        if (seq !== this.seq) return
        this.state = 'error'
      }
    },
    requirePrepayment(required: boolean) {
      this.prepaymentRequired = required
      if (required && this.form.payment === 'cash') this.form.payment = this.options ? prepaidFallback(this.options) : 'transfer'
    },
    chooseAddress(id: string) {
      this.form.addressId = id
      this.newTotals = null
    },
    async place(
      expectedTotal: number | null,
      client: OrdersApi = ordersApi(),
      newId: () => string = () => crypto.randomUUID()
    ): Promise<Order | null> {
      if (this.pending) return null
      const signature = cartSignature(useCartStore().server.lines)
      if (this.clientId !== null && this.attemptSignature !== signature) this.clientId = null
      const reused = this.clientId !== null
      if (this.clientId === null) this.clientId = newId()
      this.attemptSignature = signature
      const payload = placePayload(this.form, this.clientId, expectedTotal)
      if (!payload) {
        this.errorCode = 'delivery.no_address'
        return null
      }
      const generation = this.generation
      this.pending = true
      this.errorCode = null
      this.minTotal = null
      this.newTotals = null
      this.problemLines = []
      this.clickUnavailable = false
      this.paymeUnavailable = false
      try {
        const order = await client.place(payload)
        if (generation !== this.generation) return null
        if (reused && orderSignature(order) !== signature) {
          this.clientId = null
          this.pending = false
          return await this.place(expectedTotal, client, newId)
        }
        this.clientId = null
        this.attemptSignature = null
        this.form = defaultForm()
        void useCartStore().load()
        useBuyAgainStore().invalidate()
        return order
      } catch (error) {
        if (generation !== this.generation) return null
        const code = errorCodeOf(error)
        const fields = error instanceof ApiError ? error.fields : null
        this.errorCode = code
        if (code === 'order.below_minimum') this.minTotal = Number(fields?.min_total ?? this.options?.min_total ?? 0)
        if (code === 'order.total_changed') this.newTotals = newTotalsOf(fields)
        if (code === 'order.prepayment_required') this.requirePrepayment(true)
        if (code === 'order.payment_invalid' && fields?.payment_method === 'unavailable' && (payload.payment_method === 'click' || payload.payment_method === 'payme')) {
          if (payload.payment_method === 'click') this.clickUnavailable = true
          else this.paymeUnavailable = true
          void this.load(client)
        }
        this.problemLines = problemLinesOf(fields)
        this.problemSignature = signature
        return null
      } finally {
        if (generation === this.generation) this.pending = false
      }
    },
    clearProblems() {
      this.problemLines = []
      this.clickUnavailable = false
      this.paymeUnavailable = false
      this.problemSignature = null
    },
    cartChanged(signature: string) {
      if (this.problemSignature !== null && signature !== this.problemSignature) this.clearProblems()
      if (!this.pending && this.clientId !== null && this.attemptSignature !== signature) {
        this.clientId = null
        this.attemptSignature = null
      }
    },
    resetForSession() {
      const generation = this.generation + 1
      this.$reset()
      this.generation = generation
    }
  }
})
