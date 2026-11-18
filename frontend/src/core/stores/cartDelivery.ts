import { defineStore } from 'pinia'
import { deliveryApi, type DeliveryApi, type DeliveryQuote } from '../api/delivery'
import { amountToFree } from '../domain/delivery'
import { errorCodeOf } from '../i18n/errors'
import { useCartStore } from './cart'

export type QuoteState = 'idle' | 'loading' | 'ready' | 'no_address' | 'error'

export const useCartDeliveryStore = defineStore('cartDelivery', {
  state: () => ({
    state: 'idle' as QuoteState,
    quote: null as DeliveryQuote | null,
    errorCode: null as string | null,
    seq: 0
  }),
  getters: {
    deliverable: (state): boolean => state.state === 'ready' && state.quote?.deliverable === true,
    outside: (state): boolean => state.state === 'ready' && state.quote?.deliverable === false,
    fee: (state): number | null => (state.state === 'ready' && state.quote?.deliverable ? state.quote.fee : null),
    toFree: (state): number | null => (state.state === 'ready' ? amountToFree(state.quote) : null)
  },
  actions: {
    async refresh(addressId: string | null, client: DeliveryApi = deliveryApi()) {
      const seq = this.seq + 1
      this.seq = seq
      this.errorCode = null
      if (addressId === null) {
        this.quote = null
        this.state = 'no_address'
        return
      }
      this.state = 'loading'
      const cart = useCartStore()
      try {
        await cart.idle()
        if (seq !== this.seq) return
        const quote = await client.quote(addressId)
        if (seq !== this.seq) return
        if (quote.subtotal !== cart.server.subtotal) return
        this.quote = quote
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.seq) return
        const code = errorCodeOf(error)
        this.quote = null
        this.errorCode = code
        this.state = code === 'delivery.no_address' ? 'no_address' : 'error'
      }
    },
    reset() {
      this.seq += 1
      this.quote = null
      this.errorCode = null
      this.state = 'idle'
    }
  }
})
