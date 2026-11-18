import { api, type ApiClient } from './client'
import type { ProductUnit } from './products'

export type Availability = 'in' | 'low' | 'out'

export interface LocalNames {
  name_uz: string
  name_ru: string
}

export interface CatalogPhoto {
  thumb_url: string
  full_url: string
}

export interface CategoryTile extends LocalNames {
  id: string
  photo: { thumb_url: string } | null
  product_count: number
}

export interface Crumb extends LocalNames {
  id: string
}

export interface ProductCardData extends LocalNames {
  id: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
  price: number
  availability: Availability
  photo: CatalogPhoto | null
}

export interface CatalogHome {
  store: { name: string }
  categories: CategoryTile[]
}

export interface CatalogCategory {
  category: Crumb & { parent_id: string | null }
  children: CategoryTile[]
  breadcrumbs: Crumb[]
}

export interface ProductPage {
  items: ProductCardData[]
  next_cursor: string | null
}

export interface ProductDetail extends ProductCardData {
  photos: CatalogPhoto[]
  breadcrumbs: Crumb[]
}

export interface SearchResult {
  items: ProductCardData[]
  query: string
}

export function catalogApi(client: ApiClient = api) {
  const base = '/catalog'
  return {
    home: () => client.request<CatalogHome>(`${base}/home`),
    category: (id: string) => client.request<CatalogCategory>(`${base}/categories/${encodeURIComponent(id)}`),
    products: (id: string, cursor: string | null = null, limit = 30) => {
      const query = new URLSearchParams({ limit: String(limit) })
      if (cursor) query.set('cursor', cursor)
      return client.request<ProductPage>(`${base}/categories/${encodeURIComponent(id)}/products?${query.toString()}`)
    },
    product: (id: string) => client.request<{ product: ProductDetail }>(`${base}/products/${encodeURIComponent(id)}`),
    search: (q: string, limit = 20) => client.request<SearchResult>(`${base}/search?${new URLSearchParams({ q, limit: String(limit) }).toString()}`)
  }
}

export type CatalogApi = ReturnType<typeof catalogApi>
