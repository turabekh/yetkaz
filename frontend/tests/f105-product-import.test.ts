// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import ProductImportPage from '../src/ui/admin/ProductImportPage.vue'
import ProductsPage from '../src/ui/admin/ProductsPage.vue'
import { messages } from '../src/core/i18n'
import en from '../src/core/i18n/en'
import { adminNav, visibleNav } from '../src/core/domain/adminNav'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const clean = { commit: false, rows: 3, create: 2, update: 1, opening_lines: 2, categories_created: 1, errors: [] }
const withErrors = {
  ...clean,
  errors: [
    { row: 2, column: 'price', code: 'import.price_invalid' },
    { row: 1, column: null, code: 'import.duplicate_column' }
  ]
}

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubApi(handler: Handler) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = handler(url, init)
    if (handled) return handled
    if (url === '/api/admin/categories') return json({ items: [] })
    if (url.startsWith('/api/admin/products?')) return json({ items: [], total: 0, limit: 50, offset: 0 })
    return json({ code: 'internal', message: 'x', fields: null }, 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

async function mountPage(component: unknown, path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/products', name: 'admin-products', component: empty },
      { path: '/admin/products/import', name: 'admin-product-import', component: empty },
      { path: '/admin/products/new', name: 'admin-product-new', component: empty },
      { path: '/admin/products/:id', name: 'admin-product-edit', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof ProductImportPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

type Wrapper = Awaited<ReturnType<typeof mountPage>>['wrapper']

async function choose(wrapper: Wrapper, name = 'goods.csv') {
  const file = new File(['name_uz,name_ru\n'], name, { type: 'text/csv' })
  const input = wrapper.find('[data-test="import-file"]')
  Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
  await input.trigger('change')
  return file
}

function button(wrapper: Wrapper, name: string) {
  return wrapper.find(`[data-test="import-${name}"]`)
}

function importCalls(fetchFn: ReturnType<typeof stubApi>) {
  return fetchFn.mock.calls.filter(([url]) => url.startsWith('/api/admin/products/import?'))
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('F-105 product import page', () => {
  it('links the template download', async () => {
    stubApi(() => undefined)
    const { wrapper } = await mountPage(ProductImportPage, '/admin/products/import')
    expect(wrapper.find('[data-test="import-template"]').attributes('href')).toBe('/api/admin/products/import/template')
  })

  it('dry run sends the file as FormData with commit=false and shows the summary', async () => {
    const fetchFn = stubApi((url) => (url.startsWith('/api/admin/products/import?') ? json(clean) : undefined))
    const { wrapper } = await mountPage(ProductImportPage, '/admin/products/import')
    expect(button(wrapper, 'check').attributes('disabled')).toBeDefined()
    const file = await choose(wrapper)
    await button(wrapper, 'check').trigger('click')
    await flushPromises()
    const [url, init] = importCalls(fetchFn)[0] ?? []
    expect(url).toBe('/api/admin/products/import?commit=false')
    expect(init?.method).toBe('POST')
    expect(init?.body).toBeInstanceOf(FormData)
    expect((init?.body as FormData).get('file')).toBeInstanceOf(File)
    expect(((init?.body as FormData).get('file') as File).name).toBe(file.name)
    const counts = wrapper.find('[data-test="import-counts"]').text()
    expect(counts).toContain('Rows: 3')
    expect(counts).toContain('New products: 2')
    expect(counts).toContain('Updated products: 1')
    expect(counts).toContain('Opening stock lines: 2')
    expect(counts).toContain('New categories: 1')
    expect(wrapper.find('[data-test="import-clean"]').exists()).toBe(true)
  })

  it('renders row errors with translated codes and keeps Import disabled', async () => {
    stubApi((url) => (url.startsWith('/api/admin/products/import?') ? json(withErrors) : undefined))
    const { wrapper } = await mountPage(ProductImportPage, '/admin/products/import')
    await choose(wrapper)
    await button(wrapper, 'check').trigger('click')
    await flushPromises()
    const codes = wrapper.findAll('[data-test="import-error-code"]').map((cell) => cell.text())
    expect(codes).toEqual([en.errors.import.price_invalid, en.errors.import.duplicate_column])
    const table = wrapper.find('[data-test="data-table"]').text()
    expect(table).toContain('price')
    expect(table).toContain(en.productImport.anyColumn)
    expect(button(wrapper, 'commit').attributes('disabled')).toBeDefined()
  })

  it('enables Import only after a clean dry run and resets it when the file changes', async () => {
    stubApi((url) => (url.startsWith('/api/admin/products/import?') ? json(clean) : undefined))
    const { wrapper } = await mountPage(ProductImportPage, '/admin/products/import')
    await choose(wrapper)
    expect(button(wrapper, 'commit').attributes('disabled')).toBeDefined()
    await button(wrapper, 'check').trigger('click')
    await flushPromises()
    expect(button(wrapper, 'commit').attributes('disabled')).toBeUndefined()
    await choose(wrapper, 'other.csv')
    expect(button(wrapper, 'commit').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="import-report"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="import-filename"]').text()).toBe('other.csv')
  })

  it('commits and shows the success state with counts and a link to products', async () => {
    const fetchFn = stubApi((url) => {
      if (url === '/api/admin/products/import?commit=false') return json(clean)
      if (url === '/api/admin/products/import?commit=true') return json({ ...clean, commit: true })
      return undefined
    })
    const { wrapper, router } = await mountPage(ProductImportPage, '/admin/products/import')
    await choose(wrapper)
    await button(wrapper, 'check').trigger('click')
    await flushPromises()
    await button(wrapper, 'commit').trigger('click')
    await flushPromises()
    expect(importCalls(fetchFn).map(([url]) => url)).toEqual([
      '/api/admin/products/import?commit=false',
      '/api/admin/products/import?commit=true'
    ])
    const done = wrapper.find('[data-test="import-done"]')
    expect(done.text()).toContain(en.productImport.done)
    expect(done.text()).toContain('New products: 2')
    await button(wrapper, 'to-products').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('admin-products')
  })

  it('shows the error table when the commit returns 422 has_errors', async () => {
    stubApi((url) => {
      if (url === '/api/admin/products/import?commit=false') return json(clean)
      if (url === '/api/admin/products/import?commit=true')
        return json({ code: 'import.has_errors', message: 'x', fields: null, ...withErrors, commit: true }, 422)
      return undefined
    })
    const { wrapper } = await mountPage(ProductImportPage, '/admin/products/import')
    await choose(wrapper)
    await button(wrapper, 'check').trigger('click')
    await flushPromises()
    await button(wrapper, 'commit').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="import-done"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="import-error-code"]').map((cell) => cell.text())).toContain(en.errors.import.price_invalid)
    expect(button(wrapper, 'commit').attributes('disabled')).toBeDefined()
  })

  it('shows a translated message when the file is too large', async () => {
    stubApi((url) =>
      url.startsWith('/api/admin/products/import?')
        ? json({ code: 'import.too_large', message: 'x', fields: null }, 413)
        : undefined
    )
    const { wrapper } = await mountPage(ProductImportPage, '/admin/products/import')
    await choose(wrapper)
    await button(wrapper, 'check').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="import-error"]').text()).toBe(en.errors.import.too_large)
    expect(wrapper.find('[data-test="import-report"]').exists()).toBe(false)
    expect(button(wrapper, 'commit').attributes('disabled')).toBeDefined()
  })

  it('is linked from the products header and the admin nav for owner and admin', async () => {
    stubApi(() => undefined)
    const { wrapper, router } = await mountPage(ProductsPage, '/admin/products')
    await wrapper.find('[data-test="product-import"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('admin-product-import')
    expect(visibleNav(['owner'], adminNav).map((i) => i.to)).toContain('/admin/products/import')
    expect(visibleNav(['admin'], adminNav).map((i) => i.to)).toContain('/admin/products/import')
    expect(visibleNav(['picker'], adminNav).map((i) => i.to)).not.toContain('/admin/products/import')
  })

  it('has every import label and code in uz, ru and en', () => {
    for (const locale of ['uz', 'ru', 'en'] as const) {
      expect(Object.keys(messages[locale].errors.import)).toEqual(Object.keys(en.errors.import))
      expect(Object.keys(messages[locale].productImport)).toEqual(Object.keys(en.productImport))
    }
  })

  it('has an English text for every import error code the backend returns', () => {
    const backendCodes = 'barcode_conflict bool_invalid category_invalid category_too_deep cost_invalid duplicate_barcode duplicate_column duplicate_name empty encoding_invalid has_errors missing_column opening_qty_existing opening_qty_invalid price_invalid too_few_cells too_large malformed too_many_cells too_many_rows unknown_column '.trim().split(' ')
    for (const code of backendCodes) expect(en.errors.import).toHaveProperty(code)
  })
})
