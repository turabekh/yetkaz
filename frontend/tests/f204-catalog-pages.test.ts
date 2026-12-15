// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import CustomerLayout from '../src/ui/customer/CustomerLayout.vue'
import HomePage from '../src/ui/customer/HomePage.vue'
import CategoryPage from '../src/ui/customer/catalog/CategoryPage.vue'
import ProductPage from '../src/ui/customer/catalog/ProductPage.vue'
import SearchPage from '../src/ui/customer/catalog/SearchPage.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import { availabilityView, localName, pricedPerUnit, searchQuery } from '../src/core/domain/catalog'
import type { ProductCardData } from '../src/core/api/catalog'
import { fakeWebApp } from './telegramFake'
import { useCatalogStore } from '../src/core/stores/catalog'
import { useFlagsStore } from '../src/core/stores/flags'

const blank = { template: '<div />' }

function card(overrides: Partial<ProductCardData> = {}): ProductCardData {
  return { id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, availability: 'in', photo: null, ...overrides }
}

const home = {
  store: { name: 'Ali market' },
  categories: [
    { id: 'c1', name_uz: 'Sabzavotlar', name_ru: 'Овощи', photo: { thumb_url: '/t/1' }, product_count: 7 },
    { id: 'c2', name_uz: 'Non', name_ru: 'Хлеб', photo: null, product_count: 3 }
  ]
}
const category = {
  category: { id: 'c1', name_uz: 'Sabzavotlar', name_ru: 'Овощи', parent_id: null },
  children: [{ id: 'c3', name_uz: 'Kartoshka', name_ru: 'Картошка', photo: null, product_count: 2 }],
  breadcrumbs: [{ id: 'c1', name_uz: 'Sabzavotlar', name_ru: 'Овощи' }]
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

type Handler = (url: string) => Response

function stubFetch(handler: Handler) {
  const fetchFn = vi.fn(async (url: string) => handler(url))
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const catalogRoutes: Handler = (url) => {
  if (url === '/api/auth/me') return json({ code: 'auth.not_signed_in', message: 'x', fields: null }, 401)
  if (url === '/api/catalog/home') return json(home)
  if (url === '/api/catalog/categories/c1') return json(category)
  if (url.startsWith('/api/catalog/categories/c1/products')) {
    if (url.includes('cursor=next')) return json({ items: [card({ id: 'p3', name_uz: 'Piyoz', name_ru: 'Лук', availability: 'out' })], next_cursor: null })
    return json({ items: [card(), card({ id: 'p2', name_uz: 'Patir non', name_ru: 'Лепёшка', unit: 'piece', price: 4000, availability: 'low' })], next_cursor: 'next' })
  }
  if (url === '/api/catalog/products/p1') {
    return json({ product: { ...card(), photos: [{ thumb_url: '/t/a', full_url: '/f/a' }, { thumb_url: '/t/b', full_url: '/f/b' }], breadcrumbs: category.breadcrumbs } })
  }
  if (url === '/api/catalog/products/p2') {
    return json({ product: { ...card({ id: 'p2', unit: 'piece', price: 4000, availability: 'out' }), photos: [], breadcrumbs: [] } })
  }
  return json({ code: 'catalog.product_not_found', message: 'x', fields: null }, 404)
}

async function mountAt(path: string, locale = 'uz', layout: object = { template: '<router-view />' }) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useFlagsStore().apply('voice.orders', true)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/',
        component: layout,
        children: [
          { path: '', name: 'customer-home', component: HomePage },
          { path: 'c/:id', name: 'customer-category', component: CategoryPage },
          { path: 'p/:id', name: 'customer-product', component: ProductPage },
          { path: 'search', name: 'customer-search', component: SearchPage },
          { path: 'account', name: 'customer-account', component: blank },
          { path: 'account/sign-in', name: 'customer-sign-in', component: blank }
        ]
      }
    ]
  })
  await router.push(path)
  const i18n = createI18n({ legacy: false, locale, fallbackLocale, messages })
  const wrapper = mount({ template: '<router-view />' }, {
    global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs: { 'q-icon': true, 'q-spinner': true } }
  })
  await flushPromises()
  return { wrapper, router }
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('catalog domain helpers', () => {
  it('maps availability to a tone, icon and word', () => {
    expect(availabilityView('in')).toEqual({ tone: 'done', icon: 'o_check_circle', labelKey: 'catalog.availability.in' })
    expect(availabilityView('low').tone).toBe('attention')
    expect(availabilityView('out').tone).toBe('danger')
  })

  it('picks the name for the locale and prices kg and litre per unit', () => {
    expect(localName({ name_uz: 'Non', name_ru: 'Хлеб' }, 'ru')).toBe('Хлеб')
    expect(localName({ name_uz: 'Non', name_ru: 'Хлеб' }, 'uz')).toBe('Non')
    expect(localName({ name_uz: 'Non', name_ru: '' }, 'ru')).toBe('Non')
    expect([pricedPerUnit('kg'), pricedPerUnit('l'), pricedPerUnit('piece'), pricedPerUnit('pack')]).toEqual([true, true, false, false])
    expect(searchQuery('  sut ')).toBe('sut')
    expect(searchQuery('   ')).toBeNull()
  })
})

describe('customer home', () => {
  it('shows store name, address link, disabled mic, search and category tiles in the locale', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/')
    expect(wrapper.get('[data-test="store-name"]').text()).toBe('Ali market')
    expect(wrapper.get('[data-test="address-link"]').attributes('href')).toBe('/account/addresses/new')
    expect(wrapper.get('[data-test="address-link"]').text()).toContain('Manzil qoʻshing')
    const mic = wrapper.get('[data-test="mic-block"]')
    expect(mic.get('button').attributes('disabled')).toBeDefined()
    expect(mic.text()).toContain('Ovozli buyurtma uchun kiring')
    expect(mic.text()).toContain('Nima kerak? Ayting')
    expect(wrapper.find('[data-test="search-input"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="buy-again"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="categories"]').text()).toContain('Boʻlimlar')
    const tiles = wrapper.findAll('[data-test="category-tile"]')
    expect(tiles.map((tile) => tile.text())).toEqual(['Sabzavotlar', 'Non'])
    expect(tiles[0]?.attributes('href')).toBe('/c/c1')
  })

  it('links staff to their sign-in from the home page', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/')
    const link = wrapper.get('[data-test="staff-sign-in-link"]')
    expect(link.attributes('href')).toBe('/login')
    expect(link.text()).toBe('Xodimlar uchun kirish')
  })

  it('renders Russian names and a fallback store name', async () => {
    stubFetch((url) => (url === '/api/catalog/home' ? json({ ...home, store: { name: '' } }) : catalogRoutes(url)))
    const { wrapper } = await mountAt('/', 'ru')
    expect(wrapper.get('[data-test="store-name"]').text()).toBe('[Название магазина]')
    expect(wrapper.findAll('[data-test="category-tile"]').map((tile) => tile.text())).toEqual(['Овощи', 'Хлеб'])
  })

  it('sends the search to /search?q= and opens the search page with the query', async () => {
    stubFetch(catalogRoutes)
    const { wrapper, router } = await mountAt('/')
    await wrapper.get('[data-test="search-input"]').setValue(' sut ')
    await wrapper.get('[data-test="search-form"]').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/search?q=sut')
    expect((wrapper.get('[data-test="search-page-input"]').element as HTMLInputElement).value).toBe('sut')
  })

  it('shows an error with retry when home fails, then recovers', async () => {
    let fail = true
    stubFetch((url) => (url === '/api/catalog/home' && fail ? json({ code: 'x', message: 'x', fields: null }, 500) : catalogRoutes(url)))
    const { wrapper } = await mountAt('/')
    expect(wrapper.find('[data-test="catalog-error"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-test="category-tile"]')).toHaveLength(0)
    fail = false
    await wrapper.get('[data-test="catalog-error"] button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="category-tile"]')).toHaveLength(2)
  })

  it('shows the empty state when there are no categories', async () => {
    stubFetch((url) => (url === '/api/catalog/home' ? json({ ...home, categories: [] }) : catalogRoutes(url)))
    const { wrapper } = await mountAt('/')
    expect(wrapper.get('[data-test="catalog-empty"]').text()).toContain('Hozircha boʻlimlar yoʻq.')
  })
})

describe('category page', () => {
  it('shows title, child chips and product cards with price per unit and availability word, then loads more', async () => {
    const fetchFn = stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/c/c1')
    expect(wrapper.get('[data-test="category-title"]').text()).toBe('Sabzavotlar')
    expect(wrapper.get('[data-test="child-category"]').attributes('href')).toBe('/c/c3')
    const cards = wrapper.findAll('[data-test="product-card"]')
    expect(cards).toHaveLength(2)
    expect(cards[0]?.text()).toContain('Kartoshka')
    expect(cards[0]?.get('[data-test="product-price"]').text()).toBe('12 000 soʻm / kg')
    expect(cards[0]?.text()).toContain('Bor')
    expect(cards[0]?.find('[data-test="product-photo"]').exists()).toBe(true)
    expect(cards[0]?.get('[data-test="product-card-link"]').attributes('href')).toBe('/p/p1')
    expect(cards[1]?.get('[data-test="product-price"]').text()).toBe('4 000 soʻm')
    expect(cards[1]?.text()).toContain('Kam qoldi')
    await wrapper.get('[data-test="load-more"]').trigger('click')
    await flushPromises()
    expect(fetchFn.mock.calls.some(([url]) => String(url).includes('cursor=next'))).toBe(true)
    const after = wrapper.findAll('[data-test="product-card"]')
    expect(after).toHaveLength(3)
    expect(after[2]?.text()).toContain('Tugagan')
    expect(wrapper.find('[data-test="load-more"]').exists()).toBe(false)
  })

  it('never renders a stock count on a card', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/c/c1')
    for (const node of wrapper.findAll('[data-test="product-card"]')) {
      const withoutPrice = node.text().replace(node.get('[data-test="product-price"]').text(), '')
      expect(withoutPrice).not.toMatch(/\d/)
    }
  })

  it('keeps the cards and offers retry when loading more fails', async () => {
    stubFetch((url) => (url.includes('cursor=next') ? json({ code: 'x', message: 'x', fields: null }, 500) : catalogRoutes(url)))
    const { wrapper } = await mountAt('/c/c1')
    await wrapper.get('[data-test="load-more"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="product-card"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="more-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="load-more"]').exists()).toBe(true)
  })

  it('shows not found for a missing category', async () => {
    stubFetch((url) => (url.startsWith('/api/catalog/categories/') ? json({ code: 'catalog.category_not_found', message: 'x', fields: null }, 404) : catalogRoutes(url)))
    const { wrapper } = await mountAt('/c/zz')
    expect(wrapper.find('[data-test="catalog-not-found"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="product-grid"]').exists()).toBe(false)
  })
})

describe('product page', () => {
  it('shows a swipeable carousel, name, price per kg, availability word and no cart placeholder', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/p/p1')
    expect(wrapper.find('[data-test="photo-carousel"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="product-name"]').text()).toBe('Kartoshka')
    expect(wrapper.get('[data-test="product-price"]').text()).toBe('12 000 soʻm / kg')
    expect(wrapper.get('[data-test="product-availability"]').text()).toBe('Bor')
    expect(wrapper.find('[data-test="cart-soon"]').exists()).toBe(false)
  })

  it('prices a piece without a unit and shows out of stock in Russian without numbers', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/p/p2', 'ru')
    expect(wrapper.get('[data-test="product-price"]').text()).toBe('4 000 сум')
    expect(wrapper.get('[data-test="product-availability"]').text()).toBe('Нет в наличии')
    expect(wrapper.get('[data-test="product-name"]').text()).toBe('Картофель')
    expect(wrapper.find('[data-test="photo-carousel"]').exists()).toBe(false)
  })

  it('shows not found for a missing product', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/p/zz')
    expect(wrapper.find('[data-test="catalog-not-found"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="add-to-cart"]').exists()).toBe(false)
  })
})

describe('catalog inside Telegram', () => {
  it('shows the back button on category and product pages and hides it on home', async () => {
    const app = fakeWebApp()
    stubFetch(catalogRoutes)
    const { router } = await mountAt('/', 'uz', CustomerLayout)
    expect(app.BackButton.hide).toHaveBeenCalled()
    app.BackButton.show.mockClear()
    await router.push('/c/c1')
    await flushPromises()
    expect(app.BackButton.show).toHaveBeenCalled()
    app.BackButton.show.mockClear()
    await router.push('/p/p1')
    await flushPromises()
    expect(app.BackButton.show).toHaveBeenCalled()
    app.BackButton.hide.mockClear()
    await router.push('/')
    await flushPromises()
    expect(app.BackButton.hide).toHaveBeenCalled()
  })
})

function deferredFetch(base: Handler) {
  const pending: { url: string; resolve: (response: Response) => void }[] = []
  const fetchFn = vi.fn((url: string) => {
    if (url.startsWith('/api/catalog/products/') || url.includes('cursor=')) {
      return new Promise<Response>((resolve) => pending.push({ url, resolve }))
    }
    return Promise.resolve(base(url))
  })
  vi.stubGlobal('fetch', fetchFn)
  return pending
}

describe('catalog store ignores stale responses', () => {
  it('keeps the latest product when an older request answers last', async () => {
    const pending = deferredFetch(catalogRoutes)
    setActivePinia(createPinia())
    const store = useCatalogStore()
    const first = store.loadProduct('p1')
    const second = store.loadProduct('p2')
    pending[1]?.resolve(catalogRoutes('/api/catalog/products/p2'))
    await second
    pending[0]?.resolve(catalogRoutes('/api/catalog/products/p1'))
    await first
    expect(store.productId).toBe('p2')
    expect(store.product?.id).toBe('p2')
    expect(store.productState).toBe('ready')
  })

  it('drops a stale product failure after a newer success', async () => {
    const pending = deferredFetch(catalogRoutes)
    setActivePinia(createPinia())
    const store = useCatalogStore()
    const first = store.loadProduct('zz')
    const second = store.loadProduct('p1')
    pending[1]?.resolve(catalogRoutes('/api/catalog/products/p1'))
    await second
    pending[0]?.resolve(json({ code: 'x', message: 'x', fields: null }, 500))
    await first
    expect(store.productState).toBe('ready')
    expect(store.productError).toBeNull()
  })

  it('does not append a page that was requested before the same category reloaded', async () => {
    const pending = deferredFetch(catalogRoutes)
    setActivePinia(createPinia())
    const store = useCatalogStore()
    await store.loadCategory('c1')
    const more = store.loadMore()
    await store.loadCategory('c1')
    pending[0]?.resolve(catalogRoutes('/api/catalog/categories/c1/products?cursor=next'))
    expect(await more).toBe(false)
    expect(store.products.map((product) => product.id)).toEqual(['p1', 'p2'])
    expect(store.nextCursor).toBe('next')
    expect(store.moreState).toBe('idle')
  })
})

describe('browser back control', () => {
  it('is hidden on home and on category and product pages goes back, falling back to home', async () => {
    stubFetch(catalogRoutes)
    const { wrapper, router } = await mountAt('/', 'uz', CustomerLayout)
    expect(wrapper.find('[data-test="browser-back"]').exists()).toBe(false)
    await router.push('/c/c1')
    await flushPromises()
    const back = wrapper.get('[data-test="browser-back"]')
    expect(back.attributes('aria-label')).toBe('Orqaga')
    await router.push('/p/p1')
    await flushPromises()
    window.history.replaceState({ back: '/c/c1' }, '')
    await wrapper.get('[data-test="browser-back"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/c/c1')
    window.history.replaceState(null, '')
    await wrapper.get('[data-test="browser-back"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('customer-home')
    expect(wrapper.find('[data-test="browser-back"]').exists()).toBe(false)
  })

  it('is not rendered inside Telegram', async () => {
    fakeWebApp()
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/p/p1', 'uz', CustomerLayout)
    expect(wrapper.find('[data-test="product-name"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="browser-back"]').exists()).toBe(false)
  })
})

describe('catalog pages inside Telegram', () => {
  it('returns from /p/p1 to /c/c1 with the Telegram BackButton and keeps theme and insets on the page', async () => {
    const app = fakeWebApp()
    stubFetch(catalogRoutes)
    const { wrapper, router } = await mountAt('/c/c1', 'uz', CustomerLayout)
    await router.push('/p/p1')
    await flushPromises()
    const surface = wrapper.get('[data-test="customer-surface"]')
    expect(surface.attributes('data-theme')).toBe('dark')
    const style = (surface.element as HTMLElement).style
    expect(style.getPropertyValue('--tg-inset-top')).toBe('60px')
    expect(style.getPropertyValue('--tg-inset-bottom')).toBe('10px')
    const onClick = app.BackButton.onClick.mock.calls[0]?.[0] as (() => void) | undefined
    window.history.replaceState({ back: '/c/c1' }, '')
    onClick?.()
    await flushPromises()
    window.history.replaceState(null, '')
    expect(router.currentRoute.value.fullPath).toBe('/c/c1')
    expect(wrapper.get('[data-test="category-title"]').text()).toBe('Sabzavotlar')
  })
})

describe('home header per artboard', () => {
  it('links my orders to sign-in for guests and shows the address chevron and tile chevrons', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/')
    const orders = wrapper.get('[data-test="orders-link"]')
    expect(orders.attributes('aria-label')).toBe('Buyurtmalarim')
    expect(orders.attributes('href')).toBe('/account/sign-in')
    expect(wrapper.find('[data-test="address-link"] [data-test="address-chevron"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-test="category-tile-chevron"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="category-tile"] [data-test="product-photo"]').exists()).toBe(false)
  })

  it('shows no store placeholder while loading or after an error', async () => {
    let release: (response: Response) => void = () => undefined
    stubFetch((url) => (url === '/api/catalog/home' ? json({ code: 'x', message: 'x', fields: null }, 500) : catalogRoutes(url)))
    const failed = await mountAt('/')
    expect(failed.wrapper.get('[data-test="store-name"]').text()).toBe('')
    vi.stubGlobal('fetch', vi.fn((url: string) => (url === '/api/catalog/home' ? new Promise<Response>((resolve) => { release = resolve }) : Promise.resolve(catalogRoutes(url)))))
    const loading = await mountAt('/')
    expect(loading.wrapper.get('[data-test="store-name"]').text()).toBe('')
    expect(loading.wrapper.get('[data-test="store-name"]').attributes('aria-busy')).toBe('true')
    release(json(home))
    await flushPromises()
    expect(loading.wrapper.get('[data-test="store-name"]').text()).toBe('Ali market')
  })
})

describe('not found and retry', () => {
  it('shows not found with a home link and no retry for a missing product', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/p/zz')
    expect(wrapper.get('[data-test="catalog-not-found"]').text()).toContain('Bunday sahifa topilmadi.')
    expect(wrapper.get('[data-test="catalog-home-link"]').attributes('href')).toBe('/')
    expect(wrapper.find('[data-test="catalog-error"]').exists()).toBe(false)
  })

  it('offers retry for a server error on a product', async () => {
    stubFetch((url) => (url === '/api/catalog/products/p1' ? json({ code: 'x', message: 'x', fields: null }, 500) : catalogRoutes(url)))
    const { wrapper } = await mountAt('/p/p1')
    expect(wrapper.find('[data-test="catalog-not-found"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="catalog-error"] button').text()).toContain('Qayta urinish')
  })
})

describe('product carousel', () => {
  it('has labelled 48 px navigation, names each photo and the pill is not a live region', async () => {
    stubFetch(catalogRoutes)
    const { wrapper } = await mountAt('/p/p1')
    expect(wrapper.get('[data-test="photo-prev"]').attributes('aria-label')).toBe('Oldingi rasm')
    expect(wrapper.get('[data-test="photo-count"]').text()).toBe('1 / 2')
    expect(wrapper.get('[data-test="photo-carousel"] img').attributes('alt')).toBe('Kartoshka, 1 / 2')
    await wrapper.get('[data-test="photo-next"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="photo-count"]').text()).toBe('2 / 2')
    expect(wrapper.get('[data-test="product-availability"]').attributes('role')).toBeUndefined()
  })
})

describe('category infinite scroll', () => {
  it('loads the next page when the sentinel intersects, re-checks it and disconnects on unmount', async () => {
    const observers: { callback: IntersectionObserverCallback; observe: ReturnType<typeof vi.fn>; unobserve: ReturnType<typeof vi.fn>; disconnect: ReturnType<typeof vi.fn> }[] = []
    vi.stubGlobal('IntersectionObserver', class {
      observe = vi.fn()
      unobserve = vi.fn()
      disconnect = vi.fn()
      constructor(callback: IntersectionObserverCallback) {
        observers.push({ callback, observe: this.observe, unobserve: this.unobserve, disconnect: this.disconnect })
      }
    })
    const fetchFn = stubFetch((url) => {
      if (url.includes('cursor=next')) return json({ items: [card({ id: 'p3', name_uz: 'Piyoz' })], next_cursor: 'last' })
      if (url.includes('cursor=last')) return json({ items: [card({ id: 'p4', name_uz: 'Sabzi' })], next_cursor: null })
      return catalogRoutes(url)
    })
    const { wrapper } = await mountAt('/c/c1')
    const observer = observers[0]
    expect(observer?.observe).toHaveBeenCalled()
    observer?.callback([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver)
    await flushPromises()
    expect(fetchFn.mock.calls.some(([url]) => String(url).includes('cursor=next'))).toBe(true)
    expect(wrapper.findAll('[data-test="product-card"]')).toHaveLength(3)
    expect(observer?.unobserve).toHaveBeenCalled()
    expect(observer?.observe.mock.calls.length).toBeGreaterThanOrEqual(2)
    observer?.callback([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver)
    await flushPromises()
    expect(wrapper.findAll('[data-test="product-card"]')).toHaveLength(4)
    wrapper.unmount()
    expect(observer?.disconnect).toHaveBeenCalled()
  })
})
