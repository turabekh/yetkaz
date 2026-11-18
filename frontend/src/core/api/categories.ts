import { api, type ApiClient } from './client'

export interface Category {
  id: string
  parent_id: string | null
  name_uz: string
  name_ru: string
  sort: number
  product_count: number
}

export interface CategoryList {
  items: Category[]
}

export interface CategoryNames {
  name_uz: string
  name_ru: string
}

export interface CategoryCreateInput extends CategoryNames {
  parent_id: string | null
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function categoriesApi(client: ApiClient = api) {
  const base = '/admin/categories'
  const one = (id: string) => `${base}/${encodeURIComponent(id)}`
  return {
    list: () => client.request<CategoryList>(base),
    create: (input: CategoryCreateInput) =>
      client.request<Category>(base, { method: 'POST', body: JSON.stringify(input), headers: jsonHeaders }),
    rename: (id: string, names: CategoryNames) =>
      client.request<Category>(one(id), { method: 'PATCH', body: JSON.stringify(names), headers: jsonHeaders }),
    move: (id: string, parentId: string | null) =>
      client.request<Category>(`${one(id)}/move`, {
        method: 'POST',
        body: JSON.stringify({ parent_id: parentId }),
        headers: jsonHeaders
      }),
    reorder: (parentId: string | null, ids: string[]) =>
      client.request<CategoryList>(`${base}/order`, {
        method: 'PUT',
        body: JSON.stringify({ parent_id: parentId, ids }),
        headers: jsonHeaders
      }),
    remove: (id: string) => client.request<void>(one(id), { method: 'DELETE' })
  }
}

export type CategoriesApi = ReturnType<typeof categoriesApi>
