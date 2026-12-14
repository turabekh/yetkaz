import { defineStore } from 'pinia'
import { cartApi, type CartApi, type CartLine, type CartView } from '../api/cart'
import type { ProductCardData } from '../api/catalog'
import { emptyCart, isCartView, qtyText, withOverlay } from '../domain/cart'
import { errorCodeOf } from '../i18n/errors'

export type CartLoadState = 'idle' | 'loading' | 'ready' | 'error'

interface QueuedWrite {
  target: string | null
  done: Promise<void>
}

let queue: Promise<void> = Promise.resolve()
const queued = new Map<string, QueuedWrite>()

function isCustomerOwner(owner: string | null): boolean {
  return owner !== null && owner.startsWith('user:')
}

function initial() {
  return {
    owner: null as string | null,
    enabled: false,
    state: 'idle' as CartLoadState,
    loadError: null as string | null,
    server: emptyCart as CartView,
    overlay: {} as Record<string, string | null>,
    drafts: {} as Record<string, ProductCardData>,
    inflight: {} as Record<string, number>,
    errorCode: null as string | null,
    errorProduct: null as string | null,
    clearing: false,
    generation: 0
  }
}

export const useCartStore = defineStore('cart', {
  state: initial,
  getters: {
    view: (state): CartView => withOverlay(state.server, state.overlay, state.drafts),
    pending: (state) => (productId: string): boolean => (state.inflight[productId] ?? 0) > 0
  },
  actions: {
    line(productId: string): CartLine | null {
      return this.view.lines.find((line) => line.product_id === productId) ?? null
    },
    idle(): Promise<void> {
      return queue
    },
    async syncOwner(owner: string | null, client: CartApi = cartApi()) {
      if (owner === this.owner && (owner === null || this.state !== 'idle')) return
      await queue
      if (owner === this.owner && (owner === null || this.state !== 'idle')) return
      const generation = this.generation + 1
      queued.clear()
      this.$reset()
      this.generation = generation
      this.owner = owner
      this.enabled = owner !== null
      if (owner !== null) await this.load(client)
    },
    async load(client: CartApi = cartApi()) {
      if (!this.enabled) return
      const generation = this.generation
      this.state = 'loading'
      this.loadError = null
      try {
        const view = await client.get(isCustomerOwner(this.owner))
        if (generation !== this.generation) return
        if (!isCartView(view)) throw new Error('invalid cart')
        this.server = view
        this.state = 'ready'
      } catch (error) {
        if (generation !== this.generation) return
        this.loadError = errorCodeOf(error)
        this.state = 'error'
      }
    },
    setQty(product: ProductCardData | CartLine, qty: number | string, client: CartApi = cartApi()): Promise<void> {
      const productId = 'product_id' in product ? product.product_id : product.id
      if (!this.enabled) return Promise.resolve()
      if (!('product_id' in product)) this.drafts[productId] = product
      const text = qtyText(qty)
      const target = text === '0' ? null : text
      this.overlay[productId] = target
      this.errorCode = null
      this.errorProduct = null
      const waiting = queued.get(productId)
      if (waiting) {
        waiting.target = target
        return waiting.done
      }
      this.inflight[productId] = (this.inflight[productId] ?? 0) + 1
      const generation = this.generation
      const entry: QueuedWrite = { target, done: Promise.resolve() }
      const run = async () => {
        if (queued.get(productId) === entry) queued.delete(productId)
        if (generation !== this.generation) return
        const sent = entry.target
        const asCustomer = isCustomerOwner(this.owner)
        try {
          const view = sent === null ? await client.remove(productId, asCustomer) : await client.setQty(productId, sent, asCustomer)
          if (generation !== this.generation) return
          if (!isCartView(view)) throw new Error('invalid cart')
          this.server = view
          this.state = 'ready'
        } catch (error) {
          if (generation !== this.generation) return
          this.errorCode = errorCodeOf(error)
          this.errorProduct = productId
          if (!queued.has(productId)) delete this.overlay[productId]
        } finally {
          if (generation === this.generation) {
            const left = (this.inflight[productId] ?? 1) - 1
            this.inflight[productId] = left
            if (left === 0) {
              delete this.overlay[productId]
              delete this.drafts[productId]
            }
          }
        }
      }
      entry.done = queue.then(run)
      queued.set(productId, entry)
      queue = entry.done
      return entry.done
    },
    runWrite<T extends { cart: CartView }>(request: () => Promise<T>): Promise<T | null> {
      if (!this.enabled) return Promise.resolve(null)
      const generation = this.generation
      const done = queue.then(async () => {
        if (generation !== this.generation) return null
        const result = await request()
        if (generation !== this.generation) return null
        if (!isCartView(result.cart)) throw new Error('invalid cart')
        this.server = result.cart
        this.state = 'ready'
        return result
      })
      queue = done.then(
        () => undefined,
        () => undefined
      )
      return done
    },
    remove(line: CartLine, client: CartApi = cartApi()): Promise<void> {
      return this.setQty(line, 0, client)
    },
    clear(client: CartApi = cartApi()): Promise<boolean> {
      if (!this.enabled) return Promise.resolve(false)
      const generation = this.generation
      this.clearing = true
      this.errorCode = null
      this.errorProduct = null
      const done = queue.then(async () => {
        if (generation !== this.generation) return false
        try {
          const view = await client.clear(isCustomerOwner(this.owner))
          if (generation !== this.generation) return false
          if (!isCartView(view)) throw new Error('invalid cart')
          this.server = view
          this.overlay = {}
          this.drafts = {}
          this.state = 'ready'
          return true
        } catch (error) {
          if (generation === this.generation) this.errorCode = errorCodeOf(error)
          return false
        } finally {
          if (generation === this.generation) this.clearing = false
        }
      })
      queue = done.then(() => undefined)
      return done
    },
    clearError() {
      this.errorCode = null
      this.errorProduct = null
    }
  }
})
