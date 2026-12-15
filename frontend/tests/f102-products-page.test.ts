// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import ProductsPage from '../src/ui/admin/ProductsPage.vue'
import ProductFormPage from '../src/ui/admin/ProductFormPage.vue'
import { messages } from '../src/core/i18n'
import type { Product, ProductDetail } from '../src/core/api/products'
import { adminNav, visibleNav } from '../src/core/domain/adminNav'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function product(id: string, overrides: Partial<Product> = {}): Product {
  return {
    id,
    category_id: 'food',
    name_uz: `${id}-uz`,
    name_ru: `${id}-ru`,
    unit: 'piece',
    step: '1.000',
    is_weighed: false,
    price: 1250000,
    last_cost: null,
    shelf_location: 'A1',
    track_expiry: false,
    low_stock_threshold: null,
    active: true,
    search_text: id,
    photo: null,
    ...overrides
  }
}

function detail(overrides: Partial<ProductDetail> = {}): ProductDetail {
  return {
    ...product('p1', { unit: 'kg', step: '0.500', is_weighed: true, price: 12000 }),
    aliases: [
      { id: 'a1', text: 'apple', source: 'manual', hits: 0 },
      { id: 'a2', text: 'olmacha', source: 'learned', hits: 3 }
    ],
    barcodes: [],
    photos: [],
    ...overrides
  }
}

const categories = [
  { id: 'food', parent_id: null, name_uz: 'Oziq', name_ru: 'Еда', sort: 0, product_count: 1 },
  { id: 'bread', parent_id: 'food', name_uz: 'Non', name_ru: 'Хлеб', sort: 0, product_count: 0 }
]

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubApi(handler: Handler = () => undefined) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = handler(url, init)
    if (handled) return handled
    if (url === '/api/admin/categories') return json({ items: categories })
    if (url.startsWith('/api/admin/products?')) return json({ items: [product('p1'), product('p2', { active: false })], total: 120, limit: 50, offset: 0 })
    if (url === '/api/admin/products/p1' && (!init?.method || init.method === 'GET')) return json(detail())
    return json({ code: 'internal', message: 'x', fields: null }, 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function makeRouter() {
  const empty = { template: '<div />' }
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/products', name: 'admin-products', component: empty },
      { path: '/admin/products/new', name: 'admin-product-new', component: empty },
      { path: '/admin/products/:id', name: 'admin-product-edit', component: empty },
      { path: '/admin/stock/adjust', name: 'admin-stock-adjust', component: empty },
      { path: '/admin/stock/:productId/history', name: 'admin-stock-history', component: empty }
    ]
  })
}

async function mountPage(component: typeof ProductsPage | typeof ProductFormPage, path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = makeRouter()
  await router.push(path)
  const wrapper = mount(component, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

function listUrls(fetchFn: ReturnType<typeof stubApi>) {
  return fetchFn.mock.calls.map(([url]) => url).filter((url) => url.startsWith('/api/admin/products?'))
}

function bodyOf(fetchFn: ReturnType<typeof stubApi>, method: string) {
  const call = fetchFn.mock.calls.find(([, init]) => init?.method === method)
  return call ? JSON.parse(String(call[1]?.body)) : undefined
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('products nav', () => {
  it('is in the admin nav for owner and admin only', () => {
    expect(visibleNav(['owner'], adminNav).map((i) => i.to)).toContain('/admin/products')
    expect(visibleNav(['admin'], adminNav).map((i) => i.to)).toContain('/admin/products')
    expect(visibleNav(['picker'], adminNav).map((i) => i.to)).not.toContain('/admin/products')
  })
})

describe('products list page', () => {
  it('shows rows with price, category, status word and a link to edit', async () => {
    stubApi()
    const { wrapper } = await mountPage(ProductsPage, '/admin/products')
    const rows = wrapper.findAll('[data-test="data-row"]')
    expect(rows).toHaveLength(2)
    expect(rows[0]?.text()).toContain('1 250 000')
    expect(rows[0]?.text()).toContain('Oziq')
    expect(rows[0]?.text()).toContain('Active')
    expect(rows[1]?.text()).toContain('Inactive')
    expect(wrapper.find('[data-test="product-link"]').attributes('href')).toBe('/admin/products/p1')
    expect(wrapper.find('[data-test="product-page"]').text()).toBe('1 / 3')
  })

  it('renders each product as one tappable phone row with category, price and status word', async () => {
    stubApi()
    const { wrapper, router } = await mountPage(ProductsPage, '/admin/products')
    const rows = wrapper.findAll('[data-test="product-row"]')
    expect(rows).toHaveLength(2)
    expect(rows[0]?.attributes('href')).toBe('/admin/products/p1')
    expect(rows[0]?.get('[data-test="product-row-category"]').text()).toContain('Oziq')
    expect(rows[0]?.get('[data-test="product-row-price"]').text()).toContain('1 250 000')
    expect(rows[0]?.get('[data-test="product-row-status"]').text()).toBe('Active')
    expect(rows[1]?.get('[data-test="product-row-status"]').text()).toBe('Inactive')
    expect(wrapper.get('[data-test="product-import"]').attributes('aria-label')).toBe(messages.en.productsAdmin.import)
    expect(wrapper.get('[data-test="product-prev"]').attributes('aria-label')).toBe(messages.en.productsAdmin.prev)
    expect(wrapper.get('[data-test="product-search"]').attributes('placeholder')).toBe(messages.en.productsAdmin.search)
    await rows[0]?.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/products/p1')
  })

  it('debounces search and sends the query once', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(ProductsPage, '/admin/products')
    vi.useFakeTimers()
    const input = wrapper.find('[data-test="product-search"]')
    await input.setValue('ol')
    await input.setValue('olma')
    expect(listUrls(fetchFn)).toHaveLength(1)
    vi.advanceTimersByTime(300)
    vi.useRealTimers()
    await flushPromises()
    const urls = listUrls(fetchFn)
    expect(urls).toHaveLength(2)
    expect(urls[1]).toContain('q=olma')
  })

  it('filters by category from the tree and by status, and pages', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(ProductsPage, '/admin/products')
    const options = wrapper.findAll('[data-test="product-category-filter"] option').map((o) => o.text())
    expect(options).toEqual(['All categories', 'Oziq', '— Non'])
    await wrapper.find('[data-test="product-category-filter"]').setValue('bread')
    await flushPromises()
    expect(listUrls(fetchFn).at(-1)).toContain('category_id=bread')
    await wrapper.find('[data-test="product-status-filter"]').setValue('inactive')
    await flushPromises()
    expect(listUrls(fetchFn).at(-1)).toContain('status=inactive')
    await wrapper.find('[data-test="product-next"]').trigger('click')
    await flushPromises()
    expect(listUrls(fetchFn).at(-1)).toContain('offset=50')
    expect(listUrls(fetchFn).at(-1)).toContain('category_id=bread')
  })

  it('shows empty and error states', async () => {
    stubApi((url) => (url.startsWith('/api/admin/products?') ? json({ items: [], total: 0, limit: 50, offset: 0 }) : undefined))
    const empty = await mountPage(ProductsPage, '/admin/products')
    expect(empty.wrapper.find('[data-test="product-empty"]').exists()).toBe(true)
    empty.wrapper.unmount()
    stubApi((url) => (url.startsWith('/api/admin/products?') ? json({ code: 'network', message: 'x', fields: null }, 503) : undefined))
    const failed = await mountPage(ProductsPage, '/admin/products')
    expect(failed.wrapper.find('[data-test="product-error"]').exists()).toBe(true)
  })
})

describe('product form page', () => {
  it('creates with integer price and string step, then opens the edit page', async () => {
    const fetchFn = stubApi((url, init) => (init?.method === 'POST' ? json(detail({ id: 'p9' }), 201) : undefined))
    const { wrapper, router } = await mountPage(ProductFormPage, '/admin/products/new')
    await wrapper.find('[data-test="product-name-uz"]').setValue('Non')
    await wrapper.find('[data-test="product-name-ru"]').setValue('Хлеб')
    await wrapper.find('[data-test="product-category"]').setValue('bread')
    const price = wrapper.find('[data-test="product-price"]')
    await price.setValue('3500')
    expect((price.element as HTMLInputElement).value).toBe('3 500')
    await wrapper.find('[data-test="product-alias-input"]').setValue('bulka')
    await wrapper.find('[data-test="product-alias-add"]').trigger('click')
    expect(wrapper.findAll('[data-test="product-alias"]').map((c) => c.text())).toEqual(['bulka'])
    await wrapper.find('[data-test="product-form"]').trigger('submit')
    await flushPromises()
    const body = bodyOf(fetchFn, 'POST')
    expect(body.price).toBe(3500)
    expect(Number.isInteger(body.price)).toBe(true)
    expect(body.step).toBe('1')
    expect(body.category_id).toBe('bread')
    expect(body.aliases).toEqual(['bulka'])
    expect(router.currentRoute.value.fullPath).toBe('/admin/products/p9')
  })

  it('after create, the next save sends only the fields changed since the create', async () => {
    const fetchFn = stubApi((url, init) => {
      if (init?.method === 'POST') return json(detail({ id: 'p9', price: 3500 }), 201)
      if (init?.method === 'PATCH') return json(detail({ id: 'p9', price: 9100 }))
      return undefined
    })
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/new')
    await wrapper.find('[data-test="product-name-uz"]').setValue('Non')
    await wrapper.find('[data-test="product-name-ru"]').setValue('Хлеб')
    await wrapper.find('[data-test="product-price"]').setValue('3500')
    await wrapper.find('[data-test="product-form"]').trigger('submit')
    await flushPromises()
    await wrapper.find('[data-test="product-price"]').setValue('9100')
    await wrapper.find('[data-test="product-form"]').trigger('submit')
    await flushPromises()
    expect(bodyOf(fetchFn, 'PATCH')).toEqual({ price: 9100 })
  })

  it('shows the weighed toggle only for kg and l', async () => {
    stubApi()
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/new')
    expect(wrapper.find('[data-test="product-weighed"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="product-weighed-hint"]').exists()).toBe(true)
    for (const unit of ['kg', 'l']) {
      await wrapper.find('[data-test="product-unit"]').setValue(unit)
      expect(wrapper.find('[data-test="product-weighed"]').exists()).toBe(true)
    }
    await wrapper.find('[data-test="product-unit"]').setValue('pack')
    expect(wrapper.find('[data-test="product-weighed"]').exists()).toBe(false)
  })

  it('links an existing product to write off or adjust with the product prefilled', async () => {
    stubApi()
    const { wrapper, router } = await mountPage(ProductFormPage, '/admin/products/p1')
    await wrapper.find('[data-test="product-stock-adjust"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/stock/adjust?product=p1')
  })

  it('has no write off link on a new product', async () => {
    stubApi()
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/new')
    expect(wrapper.find('[data-test="product-stock-adjust"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="product-stock-history"]').exists()).toBe(false)
  })

  it('opens the movement history of an existing product', async () => {
    stubApi()
    const { wrapper, router } = await mountPage(ProductFormPage, '/admin/products/p1')
    const history = wrapper.find('[data-test="product-stock-history"]')
    expect(history.text()).toContain('History')
    await history.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/stock/p1/history')
  })

  it('edits by sending only changed fields and shows learned aliases read-only', async () => {
    const fetchFn = stubApi((url, init) => (init?.method === 'PATCH' ? json(detail({ price: 15000, aliases: [] })) : undefined))
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/p1')
    expect((wrapper.find('[data-test="product-price"]').element as HTMLInputElement).value).toBe('12 000')
    expect((wrapper.find('[data-test="product-weighed"]').element as HTMLInputElement).checked).toBe(true)
    expect(wrapper.findAll('[data-test="product-alias"]').map((c) => c.text())).toEqual(['apple'])
    expect(wrapper.find('[data-test="product-learned-alias"]').text()).toBe('olmacha (3)')
    expect(wrapper.find('[data-test="product-learned-alias"] button').exists()).toBe(false)
    await wrapper.find('[data-test="product-price"]').setValue('15000')
    await wrapper.find('[data-test="product-alias-remove"]').trigger('click')
    await wrapper.find('[data-test="product-unit"]').setValue('piece')
    await wrapper.find('[data-test="product-form"]').trigger('submit')
    await flushPromises()
    expect(bodyOf(fetchFn, 'PATCH')).toEqual({ unit: 'piece', price: 15000, is_weighed: false, aliases: [] })
    expect(wrapper.find('[data-test="product-saved"]').text()).toBe('Saved')
  })

  it('shows a translated error next to the field after a failed save and keeps the input', async () => {
    stubApi((url, init) =>
      init?.method === 'PATCH' ? json({ code: 'product.price_invalid', message: 'x', fields: null }, 422) : undefined
    )
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/p1')
    await wrapper.find('[data-test="product-price"]').setValue('0')
    await wrapper.find('[data-test="product-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="product-price-error"]').text()).toBe(messages.en.errors.product.price_invalid)
    expect((wrapper.find('[data-test="product-price"]').element as HTMLInputElement).value).toBe('0')
    expect(wrapper.find('[data-test="product-saved"]').text()).toBe('')
  })

  it('shows a name taken error in Uzbek next to the Uzbek name', async () => {
    stubApi((url, init) => (init?.method === 'POST' ? json({ code: 'product.name_taken', message: 'x', fields: null }, 409) : undefined))
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/new')
    await wrapper.find('[data-test="product-name-uz"]').setValue('Non')
    await wrapper.find('[data-test="product-name-ru"]').setValue('Хлеб')
    await wrapper.find('[data-test="product-price"]').setValue('100')
    await wrapper.find('[data-test="product-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="product-name-uz-error"]').text()).toBe(messages.en.errors.product.name_taken)
  })
})
