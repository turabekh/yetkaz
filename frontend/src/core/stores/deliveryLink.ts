import { defineStore } from 'pinia'
import type { ProblemReason } from '../api/courier'
import { deliveryLinkApi, type DeliveryLinkApi, type LinkDelivery } from '../api/deliveryLink'
import { collectsCash, parseCash, problemNoteMax } from '../domain/courier'
import { errorCodeOf } from '../i18n/errors'

export type LinkState = 'idle' | 'loading' | 'ready' | 'invalid' | 'error'
export type LinkAction = 'picked_up' | 'delivered' | 'problem'

export const useDeliveryLinkStore = defineStore('deliveryLink', {
  state: () => ({
    token: null as string | null,
    delivery: null as LinkDelivery | null,
    state: 'idle' as LinkState,
    errorCode: null as string | null,
    pendingAction: null as LinkAction | null,
    actionErrorCode: null as string | null,
    seq: 0
  }),
  actions: {
    async load(token: string, client: DeliveryLinkApi = deliveryLinkApi()) {
      const seq = this.seq + 1
      this.seq = seq
      if (this.token !== token) this.delivery = null
      this.token = token
      this.state = 'loading'
      this.errorCode = null
      this.actionErrorCode = null
      try {
        const delivery = await client.get(token)
        if (seq !== this.seq) return
        this.delivery = delivery
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.seq) return
        this.errorCode = errorCodeOf(error)
        this.state = this.errorCode === 'delivery.link_invalid' ? 'invalid' : 'error'
      }
    },
    async act(kind: LinkAction, action: (token: string) => Promise<LinkDelivery>): Promise<boolean> {
      const token = this.token
      if (!token || this.pendingAction) return false
      const seq = this.seq + 1
      this.seq = seq
      this.pendingAction = kind
      this.actionErrorCode = null
      try {
        const delivery = await action(token)
        if (seq === this.seq) {
          this.delivery = delivery
          this.state = 'ready'
        }
        return true
      } catch (error) {
        if (seq !== this.seq) return false
        const code = errorCodeOf(error)
        if (code === 'delivery.link_invalid') this.state = 'invalid'
        else this.actionErrorCode = code
        return false
      } finally {
        this.pendingAction = null
      }
    },
    pickedUp(client: DeliveryLinkApi = deliveryLinkApi()) {
      return this.act('picked_up', (token) => client.pickedUp(token))
    },
    delivered(cashText: string, client: DeliveryLinkApi = deliveryLinkApi()) {
      let cash: number | null = null
      if (this.delivery && collectsCash(this.delivery)) {
        cash = parseCash(cashText)
        if (cash === null) {
          this.actionErrorCode = 'delivery.cash_invalid'
          return Promise.resolve(false)
        }
      }
      return this.act('delivered', (token) => client.delivered(token, cash))
    },
    problem(reason: ProblemReason, note: string, client: DeliveryLinkApi = deliveryLinkApi()) {
      const cleaned = note.trim().slice(0, problemNoteMax) || null
      return this.act('problem', (token) => client.problem(token, reason, cleaned))
    }
  }
})
