import { api, type ApiClient } from './client'

export const productUnits = ['piece', 'kg', 'l', 'pack'] as const
export type ProductUnit = (typeof productUnits)[number]

export const productStatuses = ['all', 'active', 'inactive'] as const
export type ProductStatus = (typeof productStatuses)[number]

export interface ProductPhoto {
  id: string
  thumb_url: string
  full_url: string
  width: number
  height: number
}

export interface Product {
  id: string
  category_id: string | null
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
  price: number
  last_cost: number | null
  shelf_location: string | null
  track_expiry: boolean
  low_stock_threshold: string | null
  active: boolean
  search_text: string
  photo: ProductPhoto | null
}

export interface ProductAlias {
  id: string
  text: string
  source: 'manual' | 'learned'
  hits: number
}

export interface ProductDetail extends Product {
  aliases: ProductAlias[]
  barcodes: string[]
  photos: ProductPhoto[]
}

export interface ProductPage {
  items: Product[]
  total: number
  limit: number
  offset: number
}

export interface ProductQuery {
  q: string
  categoryId: string | null
  status: ProductStatus
  limit: number
  offset: number
}

export interface ProductInput {
  name_uz: string
  name_ru: string
  unit: ProductUnit
  price: number
  step: string
  is_weighed: boolean
  category_id: string | null
  shelf_location: string | null
  track_expiry: boolean
  low_stock_threshold: string | null
  active: boolean
  aliases: string[]
  barcodes: string[]
}

export type ProductPatch = Partial<ProductInput>

const jsonHeaders = { 'Content-Type': 'application/json' }

export function productQueryString(query: ProductQuery): string {
  const params = new URLSearchParams()
  const q = query.q.trim()
  if (q) params.set('q', q)
  if (query.categoryId) params.set('category_id', query.categoryId)
  params.set('status', query.status)
  params.set('limit', String(query.limit))
  params.set('offset', String(query.offset))
  return params.toString()
}

export function productsApi(client: ApiClient = api) {
  const base = '/admin/products'
  const one = (id: string) => `${base}/${encodeURIComponent(id)}`
  return {
    list: (query: ProductQuery) => client.request<ProductPage>(`${base}?${productQueryString(query)}`),
    get: (id: string) => client.request<ProductDetail>(one(id)),
    create: (input: ProductInput) =>
      client.request<ProductDetail>(base, { method: 'POST', body: JSON.stringify(input), headers: jsonHeaders }),
    update: (id: string, patch: ProductPatch) =>
      client.request<ProductDetail>(one(id), { method: 'PATCH', body: JSON.stringify(patch), headers: jsonHeaders }),
    attachBarcode: (id: string, code: string) =>
      client.request<ProductDetail>(`${one(id)}/barcodes`, { method: 'POST', body: JSON.stringify({ code }), headers: jsonHeaders }),
    uploadPhoto: (id: string, file: Blob) => {
      const body = new FormData()
      body.append('file', file)
      return client.request<ProductDetail>(`${one(id)}/photos`, { method: 'POST', body })
    },
    deletePhoto: (id: string, photoId: string) =>
      client.request<ProductDetail>(`${one(id)}/photos/${encodeURIComponent(photoId)}`, { method: 'DELETE' }),
    reorderPhotos: (id: string, ids: string[]) =>
      client.request<ProductDetail>(`${one(id)}/photos/order`, { method: 'PUT', body: JSON.stringify({ ids }), headers: jsonHeaders })
  }
}

export type ProductsApi = ReturnType<typeof productsApi>
