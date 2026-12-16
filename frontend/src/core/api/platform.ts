import { api, type ApiClient } from './client'

export interface PlatformMe {
  username: string
}

export interface PlatformDomain {
  id: string
  host: string
}

export interface PlatformShopCounts {
  products: number
  customers: number
  orders_30d: number
}

export interface PlatformShop {
  id: string
  slug: string
  name: string
  active: boolean
  created_at: string
  domains: PlatformDomain[]
  default_host: string | null
  owner_username: string | null
  counts: PlatformShopCounts
}

export interface PlatformShopList {
  items: PlatformShop[]
}

export interface PlatformLoginInput {
  username: string
  password: string
}

export interface PlatformShopCreateInput {
  slug: string
  name: string
  owner_username: string
  owner_password: string
  domains?: string[]
}

export interface PlatformShopUpdateInput {
  name?: string
  active?: boolean
}

export const platformAuthRequired = 'platform.auth_required'
export const platformNotHere = 'platform.not_here'

const json = { 'Content-Type': 'application/json' }
const shopPath = (id: string) => `/platform/shops/${encodeURIComponent(id)}`

export function createPlatformApi(client: Pick<ApiClient, 'request'> = api) {
  // AI-CONTEXT: retryOnExpiry false keeps platform 401s away from the shop session refresh and sign-out.
  function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
    const init: RequestInit = body === undefined ? { method } : { method, body: JSON.stringify(body), headers: json }
    return client.request<T>(path, init, { retryOnExpiry: false })
  }

  return {
    login: (input: PlatformLoginInput) => call<PlatformMe>('/platform/auth/login', 'POST', input),
    logout: () => call<void>('/platform/auth/logout', 'POST'),
    me: () => call<PlatformMe>('/platform/me'),
    listShops: () => call<PlatformShopList>('/platform/shops'),
    createShop: (input: PlatformShopCreateInput) => call<PlatformShop>('/platform/shops', 'POST', input),
    updateShop: (id: string, input: PlatformShopUpdateInput) => call<PlatformShop>(shopPath(id), 'PATCH', input),
    addDomain: (id: string, host: string) => call<PlatformShop>(`${shopPath(id)}/domains`, 'POST', { host }),
    removeDomain: (id: string, domainId: string) =>
      call<PlatformShop>(`${shopPath(id)}/domains/${encodeURIComponent(domainId)}`, 'DELETE'),
    setOwnerPassword: (id: string, password: string) => call<void>(`${shopPath(id)}/owner-password`, 'POST', { password })
  }
}

export type PlatformApi = ReturnType<typeof createPlatformApi>

export const platformApi: PlatformApi = createPlatformApi()
