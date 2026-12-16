import { defineStore } from 'pinia'
import { ApiError } from '../api/errors'
import type { FieldErrors } from '../api/types'
import {
  platformApi,
  platformNotHere,
  type PlatformApi,
  type PlatformLoginInput,
  type PlatformShop,
  type PlatformShopCreateInput,
  type PlatformShopUpdateInput
} from '../api/platform'

export type PlatformSession = 'unknown' | 'signedOut' | 'signedIn' | 'notHere'
export type PlatformListState = 'idle' | 'loading' | 'ready' | 'error'
export type PlatformAction = 'login' | 'logout' | 'create' | 'update' | 'domain' | 'ownerPassword'

export interface PlatformCredentials {
  shopId: string
  username: string
  password: string
}

const idle = (): Record<PlatformAction, boolean> => ({
  login: false,
  logout: false,
  create: false,
  update: false,
  domain: false,
  ownerPassword: false
})

let listSeq = 0
let loading: Promise<void> | null = null

export const usePlatformStore = defineStore('platform', {
  state: () => ({
    session: 'unknown' as PlatformSession,
    username: null as string | null,
    shops: [] as PlatformShop[],
    listState: 'idle' as PlatformListState,
    listErrorCode: null as string | null,
    pending: idle(),
    errorAction: null as PlatformAction | null,
    errorCode: null as string | null,
    fieldErrors: {} as FieldErrors,
    credentials: null as PlatformCredentials | null,
    passwordSavedFor: null as string | null
  }),
  getters: {
    isEmpty: (state) => state.listState === 'ready' && state.shops.length === 0,
    shopById: (state) => (id: string) => state.shops.find((shop) => shop.id === id) ?? null
  },
  actions: {
    clearData() {
      listSeq += 1
      this.shops = []
      this.listState = 'idle'
      this.listErrorCode = null
      this.credentials = null
      this.passwordSavedFor = null
    },
    clearError() {
      this.errorAction = null
      this.errorCode = null
      this.fieldErrors = {}
    },
    absorb(error: unknown): string {
      if (!(error instanceof ApiError)) return 'unknown'
      if (error.code === platformNotHere) {
        this.session = 'notHere'
        this.username = null
        this.clearData()
      } else if (error.status === 401 && this.session !== 'notHere') {
        this.session = 'signedOut'
        this.username = null
        this.clearData()
      }
      return error.code
    },
    fail(action: PlatformAction, error: unknown) {
      this.errorAction = action
      this.errorCode = this.absorb(error)
      this.fieldErrors = error instanceof ApiError && error.fields ? error.fields : {}
    },
    ensureLoaded(client: PlatformApi = platformApi): Promise<void> {
      if (this.session !== 'unknown') return Promise.resolve()
      loading ??= this.loadMe(client).finally(() => {
        loading = null
      })
      return loading
    },
    async loadMe(client: PlatformApi = platformApi) {
      try {
        const me = await client.me()
        this.username = me.username
        this.session = 'signedIn'
      } catch (error) {
        this.absorb(error)
      }
    },
    async login(input: PlatformLoginInput, client: PlatformApi = platformApi): Promise<boolean> {
      if (this.pending.login) return false
      this.pending.login = true
      this.clearError()
      try {
        const me = await client.login(input)
        this.clearData()
        this.username = me.username
        this.session = 'signedIn'
        return true
      } catch (error) {
        this.fail('login', error)
        if (this.session === 'signedOut') this.errorCode = error instanceof ApiError ? error.code : 'unknown'
        return false
      } finally {
        this.pending.login = false
      }
    },
    async logout(client: PlatformApi = platformApi) {
      if (this.pending.logout) return
      this.pending.logout = true
      try {
        await client.logout()
      } catch (error) {
        this.absorb(error)
      } finally {
        this.pending.logout = false
        if (this.session !== 'notHere') this.session = 'signedOut'
        this.username = null
        this.clearData()
        this.clearError()
      }
    },
    async loadShops(client: PlatformApi = platformApi) {
      const seq = ++listSeq
      if (this.listState !== 'ready') this.listState = 'loading'
      this.listErrorCode = null
      try {
        const list = await client.listShops()
        if (seq !== listSeq) return
        this.shops = list.items
        this.listState = 'ready'
      } catch (error) {
        if (seq !== listSeq) return
        const code = this.absorb(error)
        if (seq !== listSeq) return
        this.listErrorCode = code
        this.listState = 'error'
      }
    },
    put(shop: PlatformShop) {
      const index = this.shops.findIndex((item) => item.id === shop.id)
      if (index === -1) this.shops = [...this.shops, shop]
      else this.shops.splice(index, 1, shop)
    },
    async run<T>(action: PlatformAction, work: () => Promise<T>): Promise<T | null> {
      if (this.pending[action]) return null
      this.pending[action] = true
      this.clearError()
      try {
        return await work()
      } catch (error) {
        this.fail(action, error)
        return null
      } finally {
        this.pending[action] = false
      }
    },
    async createShop(input: PlatformShopCreateInput, client: PlatformApi = platformApi): Promise<PlatformShop | null> {
      const shop = await this.run('create', () => client.createShop(input))
      if (!shop) return null
      this.put(shop)
      this.credentials = { shopId: shop.id, username: input.owner_username, password: input.owner_password }
      return shop
    },
    async updateShop(id: string, input: PlatformShopUpdateInput, client: PlatformApi = platformApi): Promise<boolean> {
      const shop = await this.run('update', () => client.updateShop(id, input))
      if (shop) this.put(shop)
      return shop !== null
    },
    async addDomain(id: string, host: string, client: PlatformApi = platformApi): Promise<boolean> {
      const shop = await this.run('domain', () => client.addDomain(id, host))
      if (shop) this.put(shop)
      return shop !== null
    },
    async removeDomain(id: string, domainId: string, client: PlatformApi = platformApi): Promise<boolean> {
      const shop = await this.run('domain', () => client.removeDomain(id, domainId))
      if (shop) this.put(shop)
      return shop !== null
    },
    async setOwnerPassword(id: string, password: string, client: PlatformApi = platformApi): Promise<boolean> {
      this.passwordSavedFor = null
      const done = await this.run('ownerPassword', async () => {
        await client.setOwnerPassword(id, password)
        return true
      })
      if (done) this.passwordSavedFor = id
      return done === true
    },
    forgetCredentials() {
      this.credentials = null
    }
  }
})
