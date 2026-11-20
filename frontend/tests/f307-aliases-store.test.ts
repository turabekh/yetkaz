import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { aliasQueryString, type AdminAlias, type AdminAliasPage, type AliasesApi, type AliasPatchResult } from '../src/core/api/aliases'
import { ApiError } from '../src/core/api/errors'
import type { ProductsApi } from '../src/core/api/products'
import { useAliasesStore } from '../src/core/stores/aliases'

function alias(id: string, overrides: Partial<AdminAlias> = {}): AdminAlias {
  return {
    id,
    text: `kartoshka ${id}`,
    product_id: 'p1',
    product_name_uz: 'Kartoshka',
    product_name_ru: 'Картофель',
    source: 'learned',
    hits: 3,
    last_used_at: '2026-11-19T10:00:00Z',
    created_at: '2026-11-18T10:00:00Z',
    ...overrides
  }
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function fakeApi(page: AdminAliasPage = { items: [alias('a1'), alias('a2')], total: 2, page: 1, limit: 50 }) {
  return {
    list: vi.fn(async () => page),
    update: vi.fn(async (id: string, patch: { text?: string; product_id?: string; promote?: boolean }): Promise<AliasPatchResult> => ({
      id,
      text: patch.text ?? 'kartoshka a1',
      product_id: patch.product_id ?? 'p1',
      source: patch.promote ? 'manual' : 'learned',
      hits: 3
    })),
    remove: vi.fn(async () => undefined)
  }
}

beforeEach(() => {
  setActivePinia(createPinia())
})

describe('alias query', () => {
  it('builds the query from filters and drops empty ones', () => {
    expect(aliasQueryString({ q: '  kar ', source: 'learned', productId: 'p9', page: 2, limit: 50 })).toBe(
      'q=kar&source=learned&product_id=p9&page=2&limit=50'
    )
    expect(aliasQueryString({ q: '', source: 'all', productId: null, page: 1, limit: 50 })).toBe('page=1&limit=50')
  })
})

describe('aliases store', () => {
  it('sends filters to the list call and resets to page one', async () => {
    const api = fakeApi({ items: [alias('a1')], total: 120, page: 1, limit: 50 })
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    await store.goToPage(3, api as unknown as AliasesApi)
    expect(store.page).toBe(3)
    store.setQuery('kar')
    await store.setSource('manual', api as unknown as AliasesApi)
    await store.setProductFilter({ id: 'p7', name_uz: 'Olma', name_ru: 'Яблоко' }, api as unknown as AliasesApi)
    expect(api.list).toHaveBeenLastCalledWith({ q: 'kar', source: 'manual', productId: 'p7', page: 1, limit: 50 })
    expect(store.pageCount).toBe(3)
  })

  it('ignores an older list response that arrives last', async () => {
    const first = deferred<AdminAliasPage>()
    const second = deferred<AdminAliasPage>()
    const api = fakeApi()
    api.list.mockImplementationOnce(() => first.promise).mockImplementationOnce(() => second.promise)
    const store = useAliasesStore()
    const a = store.search(api as unknown as AliasesApi)
    const b = store.search(api as unknown as AliasesApi)
    second.resolve({ items: [alias('new')], total: 1, page: 1, limit: 50 })
    await b
    first.resolve({ items: [alias('old')], total: 1, page: 1, limit: 50 })
    await a
    expect(store.items.map((item) => item.id)).toEqual(['new'])
  })

  it('shows the error code and clears rows when the list fails', async () => {
    const api = fakeApi()
    api.list.mockRejectedValueOnce(new ApiError('auth.forbidden', 403))
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    expect(store.state).toBe('error')
    expect(store.errorCode).toBe('auth.forbidden')
    expect(store.items).toEqual([])
  })

  it('sends only changed fields on edit and applies the response', async () => {
    const api = fakeApi()
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    store.startEdit('a1')
    store.setDraftText('  kartoshka a1 ')
    store.setDraftProduct({ id: 'p2', name_uz: 'Piyoz', name_ru: 'Лук' })
    await store.saveEdit(api as unknown as AliasesApi)
    expect(api.update).toHaveBeenCalledWith('a1', { product_id: 'p2' })
    expect(store.items[0]).toMatchObject({ product_id: 'p2', product_name_uz: 'Piyoz' })
    expect(store.draft).toBeNull()
    expect(store.result).toEqual({ id: 'a1', kind: 'saved' })
  })

  it('does not call the api when nothing changed', async () => {
    const api = fakeApi()
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    store.startEdit('a1')
    await store.saveEdit(api as unknown as AliasesApi)
    expect(api.update).not.toHaveBeenCalled()
  })

  it('keeps the draft and the old row when the edit is refused', async () => {
    const api = fakeApi()
    api.update.mockRejectedValueOnce(new ApiError('alias.taken', 409))
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    store.startEdit('a1')
    store.setDraftText('piyoz')
    await store.saveEdit(api as unknown as AliasesApi)
    expect(store.rowError).toEqual({ id: 'a1', code: 'alias.taken' })
    expect(store.items[0]?.text).toBe('kartoshka a1')
    expect(store.draft?.text).toBe('piyoz')
    expect(store.pendingId).toBeNull()
  })

  it('promotes a learned alias to manual', async () => {
    const api = fakeApi()
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    await store.promote('a2', api as unknown as AliasesApi)
    expect(api.update).toHaveBeenCalledWith('a2', { promote: true })
    expect(store.items[1]?.source).toBe('manual')
  })

  it('refuses a second write while one is pending', async () => {
    const pending = deferred<AliasPatchResult>()
    const api = fakeApi()
    api.update.mockImplementationOnce(() => pending.promise)
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    const first = store.promote('a1', api as unknown as AliasesApi)
    expect(await store.remove('a2', api as unknown as AliasesApi)).toBe(false)
    pending.resolve({ id: 'a1', text: 'kartoshka a1', product_id: 'p1', source: 'manual', hits: 3 })
    await first
    expect(api.remove).not.toHaveBeenCalled()
    expect(store.items).toHaveLength(2)
  })

  it('drops a row that is already gone, reloads, and removes on delete', async () => {
    const api = fakeApi()
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    api.remove.mockRejectedValueOnce(new ApiError('alias.not_found', 404))
    const loads = api.list.mock.calls.length
    await store.remove('a1', api as unknown as AliasesApi)
    expect(api.list.mock.calls.length).toBe(loads + 1)
    expect(store.notice).toBe('alias.not_found')
    expect(store.rowError).toBeNull()
    expect(store.pendingId).toBeNull()
    api.remove.mockRejectedValueOnce(new ApiError('alias.taken', 409))
    await store.remove('a1', api as unknown as AliasesApi)
    expect(store.rowError).toEqual({ id: 'a1', code: 'alias.taken' })
    expect(store.notice).toBeNull()
    await store.remove('a1', api as unknown as AliasesApi)
    expect(store.items.map((item) => item.id)).toEqual(['a2'])
    expect(store.total).toBe(1)
  })

  it('maps product search results through the admin product list', async () => {
    const list = vi.fn(async () => ({
      items: [{ id: 'p3', name_uz: 'Sabzi', name_ru: 'Морковь' }],
      total: 1,
      limit: 8,
      offset: 0
    }))
    const store = useAliasesStore()
    const found = await store.findProducts(' sab ', { list } as unknown as ProductsApi)
    expect(list).toHaveBeenCalledWith({ q: 'sab', categoryId: null, status: 'all', limit: 8, offset: 0 })
    expect(found).toEqual([{ id: 'p3', name_uz: 'Sabzi', name_ru: 'Морковь' }])
    expect(await store.findProducts('  ', { list } as unknown as ProductsApi)).toEqual([])
  })

  it('forgets everything on session reset', async () => {
    const pending = deferred<AdminAliasPage>()
    const api = fakeApi()
    const store = useAliasesStore()
    await store.search(api as unknown as AliasesApi)
    api.list.mockImplementationOnce(() => pending.promise)
    const late = store.search(api as unknown as AliasesApi)
    store.resetForSession()
    pending.resolve({ items: [alias('late')], total: 1, page: 1, limit: 50 })
    await late
    expect(store.items).toEqual([])
    expect(store.state).toBe('idle')
  })
})
