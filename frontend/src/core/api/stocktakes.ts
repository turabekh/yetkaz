import { api, type ApiClient } from './client'
import type { ProductUnit } from './products'

export const stocktakeStatuses = ['counting', 'posted', 'cancelled'] as const
export type StocktakeStatus = (typeof stocktakeStatuses)[number]
export type StocktakeScope = 'all' | 'category'

export interface Stocktake {
  id: string
  number: number
  scope: StocktakeScope
  category_id: string | null
  category_name: string | null
  status: StocktakeStatus
  note: string | null
  started_at: string
  started_by: string | null
  posted_at: string | null
  posted_by: string | null
}

export interface StocktakeLine {
  product_id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  last_cost: number | null
  expected: string
  on_hand: string
  since_start: string
  counted: string | null
  counted_at: string | null
  difference: string | null
  value_impact: number | null
  step: string
  is_weighed: boolean
}

export interface StocktakeSummary {
  total_lines: number
  counted_lines: number
  uncounted_lines: number
  changed_lines: number
  value_up: number
  value_down: number
  value_net: number
  lines_without_cost: number
}

export interface StocktakeReview {
  stocktake: Stocktake
  lines: StocktakeLine[]
  summary: StocktakeSummary
}

export interface StocktakeListItem extends Stocktake {
  counted_lines: number
  total_lines: number
}

export interface StocktakePage {
  items: StocktakeListItem[]
  next_cursor: string | null
}

export interface StartInput {
  scope: StocktakeScope
  category_id: string | null
}

const jsonHeaders = { 'Content-Type': 'application/json' }

export function stocktakesApi(client: ApiClient = api) {
  const base = '/admin/stocktakes'
  const one = (id: string) => `${base}/${encodeURIComponent(id)}`
  const line = (id: string, productId: string) => `${one(id)}/lines/${encodeURIComponent(productId)}`
  const send = <T>(path: string, method: string, body?: unknown) =>
    client.request<T>(path, body === undefined ? { method } : { method, body: JSON.stringify(body), headers: jsonHeaders })
  return {
    list: (cursor: string | null = null, limit = 50) => {
      const params = new URLSearchParams({ limit: String(limit) })
      if (cursor !== null) params.set('cursor', cursor)
      return client.request<StocktakePage>(`${base}?${params.toString()}`)
    },
    start: (input: StartInput) => send<StocktakeReview>(base, 'POST', input.scope === 'all' ? { scope: 'all' } : input),
    get: (id: string) => client.request<StocktakeReview>(one(id)),
    setCounted: (id: string, productId: string, counted: string) => send<StocktakeLine>(line(id, productId), 'PUT', { counted }),
    add: (id: string, productId: string, delta: string) => send<StocktakeLine>(`${line(id, productId)}/add`, 'POST', { delta }),
    post: (id: string) => send<StocktakeReview>(`${one(id)}/post`, 'POST'),
    cancel: (id: string) => send<Stocktake>(`${one(id)}/cancel`, 'POST')
  }
}

export type StocktakesApi = ReturnType<typeof stocktakesApi>
