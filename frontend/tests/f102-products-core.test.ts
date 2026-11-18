import { describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { productQueryString, productsApi, type ProductDetail } from '../src/core/api/products'
import { createApiClient } from '../src/core/api/client'
import {
  addAlias,
  canBeWeighed,
  emptyProductForm,
  formatPriceInput,
  formFromProduct,
  parsePrice,
  productErrorField,
  productInput,
  productPatch
} from '../src/core/domain/productForm'
import { useProductsStore } from '../src/core/stores/products'
import { translateErrorCode } from '../src/core/i18n/errors'
import { messages } from '../src/core/i18n'

function detail(overrides: Partial<ProductDetail> = {}): ProductDetail {
  return {
    id: 'p1',
    category_id: 'c1',
    name_uz: 'Olma',
    name_ru: 'Яблоко',
    unit: 'kg',
    step: '0.500',
    is_weighed: true,
    price: 12000,
    last_cost: null,
    shelf_location: 'A1',
    track_expiry: false,
    low_stock_threshold: '2.500',
    active: true,
    search_text: 'olma',
    photo: null,
    photos: [],
    aliases: [
      { id: 'a1', text: 'apple', source: 'manual', hits: 0 },
      { id: 'a2', text: 'olmacha', source: 'learned', hits: 3 }
    ],
    barcodes: [],
    ...overrides
  }
}

describe('product query', () => {
  it('sends search, category, status and paging', () => {
    const query = productQueryString({ q: ' non ', categoryId: 'c1', status: 'active', limit: 50, offset: 100 })
    expect(Object.fromEntries(new URLSearchParams(query))).toEqual({
      q: 'non',
      category_id: 'c1',
      status: 'active',
      limit: '50',
      offset: '100'
    })
  })

  it('leaves out an empty search and no category', () => {
    expect(productQueryString({ q: '', categoryId: null, status: 'all', limit: 50, offset: 0 })).toBe('status=all&limit=50&offset=0')
  })
})

describe('product form', () => {
  it('formats price with thousands and parses it to an integer', () => {
    expect(formatPriceInput('1250000')).toBe('1 250 000')
    expect(formatPriceInput('12a3.5')).toBe('1 235')
    expect(parsePrice('1 250 000')).toBe(1250000)
    expect(parsePrice('')).toBeNull()
    expect(parsePrice('12.5')).toBeNull()
  })

  it('allows weighed only for kg and l', () => {
    expect(['piece', 'kg', 'l', 'pack'].map((unit) => canBeWeighed(unit as 'kg'))).toEqual([false, true, true, false])
    const form = { ...emptyProductForm(), name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece' as const, is_weighed: true, priceText: '3 000' }
    expect(productInput(form)?.is_weighed).toBe(false)
  })

  it('builds a create payload with integer price and string step', () => {
    const form = { ...emptyProductForm(), name_uz: ' Non ', name_ru: 'Хлеб', priceText: '3 500', step: '1', aliases: ['bulka'] }
    expect(productInput(form)).toEqual({
      name_uz: 'Non',
      name_ru: 'Хлеб',
      unit: 'piece',
      price: 3500,
      step: '1',
      is_weighed: false,
      category_id: null,
      shelf_location: null,
      track_expiry: false,
      low_stock_threshold: null,
      active: true,
      aliases: ['bulka'],
      barcodes: []
    })
  })

  it('reads a product into the form with manual aliases only', () => {
    const form = formFromProduct(detail())
    expect(form.step).toBe('0.5')
    expect(form.low_stock_threshold).toBe('2.5')
    expect(form.priceText).toBe('12 000')
    expect(form.aliases).toEqual(['apple'])
  })

  it('patches only the changed fields', () => {
    const initial = formFromProduct(detail())
    expect(productPatch(initial, { ...initial })).toEqual({})
    const changed = { ...initial, priceText: '13 500', shelf_location: '', aliases: ['apple', 'yabloko'] }
    expect(productPatch(initial, changed)).toEqual({ price: 13500, shelf_location: null, aliases: ['apple', 'yabloko'] })
  })

  it('adds aliases without duplicates', () => {
    expect(addAlias(['Apple'], ' apple ')).toEqual(['Apple'])
    expect(addAlias(['Apple'], 'olma')).toEqual(['Apple', 'olma'])
    expect(addAlias([], '  ')).toEqual([])
  })

  it('maps error codes to fields and translates every product code in all locales', () => {
    expect(productErrorField('product.price_invalid')).toBe('price')
    expect(productErrorField('product.not_found')).toBeNull()
    const codes = ['not_found', 'name_taken', 'name_invalid', 'unit_invalid', 'step_invalid', 'weighed_unit', 'price_invalid', 'threshold_invalid', 'shelf_invalid', 'category_not_found', 'alias_invalid', 'field_invalid']
    for (const locale of ['uz', 'ru', 'en'] as const) {
      const product = messages[locale].errors.product as Record<string, string>
      for (const code of codes) expect(product[code]).toBeTruthy()
    }
    const t = (key: string) => key
    expect(translateErrorCode(t, 'product.weighed_unit')).toBe('errors.product.weighed_unit')
  })
})

describe('products store', () => {
  function json(body: unknown, status = 200): Response {
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  }

  it('resets offset on filter change and pages by limit', async () => {
    setActivePinia(createPinia())
    const fetchFn = vi.fn(async () => json({ items: [], total: 120, limit: 50, offset: 0 }))
    const client = productsApi(createApiClient(fetchFn))
    const store = useProductsStore()
    await store.goToPage(2, client)
    await store.filterStatus('inactive', client)
    const urls = fetchFn.mock.calls.map((call) => String((call as unknown[])[0]))
    expect(urls[0]).toContain('offset=100')
    expect(urls[1]).toContain('status=inactive')
    expect(urls[1]).toContain('offset=0')
  })

  it('keeps the error and no saved flag after a failed save', async () => {
    setActivePinia(createPinia())
    const fetchFn = vi.fn(async () => json({ code: 'product.name_taken', message: 'x', fields: null }, 409))
    const client = productsApi(createApiClient(fetchFn))
    const store = useProductsStore()
    await store.open(null, client)
    const form = { ...emptyProductForm(), name_uz: 'Non', name_ru: 'Хлеб', priceText: '100' }
    expect(await store.save(emptyProductForm(), form, client)).toBeNull()
    expect(store.actionError?.code).toBe('product.name_taken')
    expect(store.saved).toBe(false)
    expect(store.pending).toBe(false)
  })
})
