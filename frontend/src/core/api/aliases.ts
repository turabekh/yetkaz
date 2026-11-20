import { api, type ApiClient } from './client'

export type AliasSource = 'manual' | 'learned'

export interface AdminAlias {
  id: string
  text: string
  product_id: string
  product_name_uz: string
  product_name_ru: string
  source: AliasSource
  hits: number
  last_used_at: string | null
  created_at: string | null
}

export interface AdminAliasPage {
  items: AdminAlias[]
  total: number
  page: number
  limit: number
}

export interface AliasPatch {
  text?: string
  product_id?: string
  promote?: boolean
}

export interface AliasPatchResult {
  id: string
  text: string
  product_id: string
  source: AliasSource
  hits: number
}

export interface AliasQuery {
  q: string
  source: AliasSource | 'all'
  productId: string | null
  page: number
  limit: number
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function aliasQueryString(query: AliasQuery): string {
  const params = new URLSearchParams()
  const q = query.q.trim()
  if (q) params.set('q', q)
  if (query.source !== 'all') params.set('source', query.source)
  if (query.productId) params.set('product_id', query.productId)
  params.set('page', String(query.page))
  params.set('limit', String(query.limit))
  return params.toString()
}

export function aliasesApi(client: ApiClient = api) {
  const base = '/admin/aliases'
  const one = (id: string) => `${base}/${encodeURIComponent(id)}`
  return {
    list: (query: AliasQuery) => client.request<AdminAliasPage>(`${base}?${aliasQueryString(query)}`),
    update: (id: string, patch: AliasPatch) =>
      client.request<AliasPatchResult>(one(id), { method: 'PATCH', body: JSON.stringify(patch), headers: jsonHeaders }),
    remove: (id: string) => client.request<void>(one(id), { method: 'DELETE' })
  }
}

export type AliasesApi = ReturnType<typeof aliasesApi>
