// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import ProductPhoto from '../src/ui/base/ProductPhoto.vue'
import ProductsPage from '../src/ui/admin/ProductsPage.vue'
import ProductFormPage from '../src/ui/admin/ProductFormPage.vue'
import ComponentGalleryPage from '../src/ui/admin/dev/ComponentGalleryPage.vue'
import { messages } from '../src/core/i18n'
import { createApiClient, type FetchFn } from '../src/core/api/client'
import { productsApi, type Product, type ProductDetail, type ProductPhoto as Photo } from '../src/core/api/products'
import { photoOrderWithFirst } from '../src/core/domain/productPhotos'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function photo(id: string): Photo {
  return { id, thumb_url: `/api/files/products/${id}/thumb`, full_url: `/api/files/products/${id}/full`, width: 800, height: 600 }
}

function product(id: string, overrides: Partial<Product> = {}): Product {
  return {
    id,
    category_id: null,
    name_uz: `${id}-uz`,
    name_ru: `${id}-ru`,
    unit: 'piece',
    step: '1.000',
    is_weighed: false,
    price: 5000,
    last_cost: null,
    shelf_location: null,
    track_expiry: false,
    low_stock_threshold: null,
    active: true,
    search_text: id,
    photo: null,
    ...overrides
  }
}

function detail(photos: Photo[]): ProductDetail {
  return { ...product('p1'), photo: photos[0] ?? null, photos, aliases: [], barcodes: [] }
}

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubApi(handler: Handler = () => undefined, photos: Photo[] = [photo('f1'), photo('f2')]) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = handler(url, init)
    if (handled) return handled
    if (url === '/api/admin/categories') return json({ items: [] })
    if (url.startsWith('/api/admin/products?')) return json({ items: [product('p1', { photo: photo('f1') }), product('p2')], total: 2, limit: 50, offset: 0 })
    if (url === '/api/admin/products/p1' && (!init?.method || init.method === 'GET')) return json(detail(photos))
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
      { path: '/admin/products/:id', name: 'admin-product-edit', component: empty }
    ]
  })
}

function plugins() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const i18n = createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages })
  const quasar: [typeof Quasar, object] = [Quasar, {}]
  return [pinia, i18n, quasar] as const
}

const stubs = { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }

async function mountPage(component: typeof ProductsPage | typeof ProductFormPage, path: string) {
  const [pinia, i18n, quasar] = plugins()
  const router = makeRouter()
  await router.push(path)
  const wrapper = mount(component, { attachTo: document.body, global: { plugins: [pinia, router, i18n, quasar], stubs } })
  await flushPromises()
  return wrapper
}

function pickFile(input: HTMLInputElement, file: File) {
  Object.defineProperty(input, 'files', { value: [file], configurable: true })
  input.dispatchEvent(new Event('change'))
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('photo api', () => {
  it('uploads FormData to the product photos url without a JSON content type', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => json(detail([photo('f1')]), 201))
    const file = new File(['x'], 'a.jpg', { type: 'image/jpeg' })
    await productsApi(createApiClient(fetchFn)).uploadPhoto('p1', file)
    const [url, init] = fetchFn.mock.calls[0] ?? []
    expect(url).toBe('/api/admin/products/p1/photos')
    expect(init?.method).toBe('POST')
    expect(init?.body).toBeInstanceOf(FormData)
    expect((init?.body as FormData).get('file')).toBeInstanceOf(File)
    const headers = new Headers(init?.headers)
    expect(headers.get('Content-Type')).toBeNull()
  })

  it('deletes and reorders through the photo urls', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => json(detail([])))
    const client = productsApi(createApiClient(fetchFn))
    await client.deletePhoto('p1', 'f2')
    await client.reorderPhotos('p1', ['f2', 'f1'])
    expect(fetchFn.mock.calls[0]?.[0]).toBe('/api/admin/products/p1/photos/f2')
    expect(fetchFn.mock.calls[0]?.[1]?.method).toBe('DELETE')
    expect(fetchFn.mock.calls[1]?.[0]).toBe('/api/admin/products/p1/photos/order')
    expect(fetchFn.mock.calls[1]?.[1]?.method).toBe('PUT')
    expect(JSON.parse(String(fetchFn.mock.calls[1]?.[1]?.body))).toEqual({ ids: ['f2', 'f1'] })
  })

  it('moves a photo to the front keeping the rest in order', () => {
    expect(photoOrderWithFirst([photo('a'), photo('b'), photo('c')], 'c')).toEqual(['c', 'a', 'b'])
    expect(photoOrderWithFirst([photo('a')], 'zz')).toEqual(['a'])
  })
})

describe('ProductPhoto', () => {
  function mountPhoto(props: { photo: Photo | null; alt: string; size?: 'thumb' | 'full' }) {
    const [pinia, i18n, quasar] = plugins()
    return mount(ProductPhoto, { props, global: { plugins: [pinia, i18n, quasar], stubs } })
  }

  it('shows a placeholder and no img when the photo is null', () => {
    const wrapper = mountPhoto({ photo: null, alt: 'Olma' })
    expect(wrapper.find('[data-test="product-photo-placeholder"]').attributes('aria-label')).toBe('Olma')
    expect(wrapper.find('img').exists()).toBe(false)
  })

  it('renders a lazy thumb or full image', () => {
    expect(mountPhoto({ photo: photo('f1'), alt: 'Olma' }).find('img').attributes()).toMatchObject({ src: '/api/files/products/f1/thumb', loading: 'lazy', alt: 'Olma' })
    expect(mountPhoto({ photo: photo('f1'), alt: 'Olma', size: 'full' }).find('img').attributes('src')).toBe('/api/files/products/f1/full')
  })

  it('falls back to the placeholder when the image fails to load', async () => {
    const wrapper = mountPhoto({ photo: photo('f1'), alt: 'Olma' })
    await wrapper.find('img').trigger('error')
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('[data-test="product-photo-placeholder"]').exists()).toBe(true)
  })

  it('is in the component gallery', () => {
    const [pinia, i18n, quasar] = plugins()
    const wrapper = mount(ComponentGalleryPage, { global: { plugins: [pinia, i18n, quasar], stubs: { ...stubs, BarcodeScanner: true } } })
    expect(wrapper.find('[data-test="gallery-photo"]').findAll('[data-test="product-photo"]').length).toBeGreaterThan(1)
  })
})

describe('product list thumbs', () => {
  it('shows the thumb and a placeholder when a product has no photo', async () => {
    stubApi()
    const wrapper = await mountPage(ProductsPage, '/admin/products')
    const thumbs = wrapper.findAll('[data-test="product-thumb"]')
    expect(thumbs[0]?.find('img').attributes('src')).toBe('/api/files/products/f1/thumb')
    expect(thumbs[1]?.find('[data-test="product-photo-placeholder"]').exists()).toBe(true)
  })
})

describe('product form photos', () => {
  it('asks to save first on a new product', async () => {
    stubApi()
    const wrapper = await mountPage(ProductFormPage, '/admin/products/new')
    expect(wrapper.find('[data-test="product-photos-save-first"]').text()).toBe('Save the product first, then add photos.')
    expect(wrapper.find('[data-test="product-photo-camera-input"]').exists()).toBe(false)
  })

  it('has a camera input with capture and a chooser without it', async () => {
    stubApi()
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    const camera = wrapper.find('[data-test="product-photo-camera-input"]')
    const chooser = wrapper.find('[data-test="product-photo-choose-input"]')
    expect(camera.attributes()).toMatchObject({ type: 'file', accept: 'image/*', capture: 'environment' })
    expect(chooser.attributes('accept')).toBe('image/*')
    expect(chooser.attributes('capture')).toBeUndefined()
    const click = vi.spyOn(camera.element as HTMLInputElement, 'click')
    await wrapper.find('[data-test="product-photo-take"]').trigger('click')
    expect(click).toHaveBeenCalledOnce()
  })

  it('disables taking and choosing photos at the limit of 8', async () => {
    stubApi(undefined, Array.from({ length: 8 }, (_, i) => photo(`f${i}`)))
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    expect(wrapper.find('[data-test="product-photo-take"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="product-photo-choose"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-test="product-photos-full"]').text()).toContain('at most 8 photos')
  })

  it('keeps photo buttons enabled below the limit', async () => {
    stubApi()
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    expect(wrapper.find('[data-test="product-photo-choose"]').attributes('disabled')).toBeUndefined()
    expect(wrapper.find('[data-test="product-photos-full"]').exists()).toBe(false)
  })

  it('shows the photos with the first marked main', async () => {
    stubApi()
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    const items = wrapper.findAll('[data-test="product-photo-item"]')
    expect(items).toHaveLength(2)
    expect(items[0]?.find('[data-test="product-photo-primary"]').text()).toBe('Main photo')
    expect(items[1]?.find('[data-test="product-photo-primary"]').exists()).toBe(false)
    expect(items[0]?.find('[data-test="product-photo-first"]').exists()).toBe(false)
  })

  it('uploads a taken photo, shows pending, then the new photo, keeping unsaved edits', async () => {
    let release: (value: Response) => void = () => undefined
    const fetchFn = stubApi(() => undefined, [])
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    expect(wrapper.find('[data-test="product-photos-empty"]').exists()).toBe(true)
    await wrapper.find('[data-test="product-name-uz"]').setValue('Yangi')
    const base = fetchFn.getMockImplementation()
    fetchFn.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === '/api/admin/products/p1/photos') return new Promise<Response>((resolve) => { release = resolve })
      return (base as (u: string, i?: RequestInit) => Promise<Response>)(url, init)
    })
    pickFile(wrapper.find('[data-test="product-photo-camera-input"]').element as HTMLInputElement, new File(['x'], 'cam.jpg', { type: 'image/jpeg' }))
    await flushPromises()
    expect(wrapper.find('[data-test="product-photo-status"]').text()).toBe('Uploading photo…')
    expect(wrapper.find('[data-test="product-photo-choose"]').attributes('disabled')).toBeDefined()
    release(json(detail([photo('f9')]), 201))
    await flushPromises()
    expect(wrapper.find('[data-test="product-photo-status"]').text()).toBe('')
    expect(wrapper.find('[data-test="product-photo-item"] img').attributes('src')).toBe('/api/files/products/f9/thumb')
    expect((wrapper.find('[data-test="product-name-uz"]').element as HTMLInputElement).value).toBe('Yangi')
    const upload = fetchFn.mock.calls.find(([url]) => url === '/api/admin/products/p1/photos')
    expect(upload?.[1]?.body).toBeInstanceOf(FormData)
  })

  it('shows a translated error and keeps the old photos when upload fails', async () => {
    stubApi((url, init) => (url === '/api/admin/products/p1/photos' && init?.method === 'POST' ? json({ code: 'product.photo_too_large', message: 'x', fields: null }, 413) : undefined))
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    pickFile(wrapper.find('[data-test="product-photo-choose-input"]').element as HTMLInputElement, new File(['x'], 'big.jpg', { type: 'image/jpeg' }))
    await flushPromises()
    expect(wrapper.find('[data-test="product-photo-error"]').text()).toBe('This photo is larger than 10 MB. Choose a smaller one.')
    expect(wrapper.findAll('[data-test="product-photo-item"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="product-photo-status"]').text()).toBe('')
  })

  it('deletes a photo', async () => {
    const fetchFn = stubApi((url, init) => (init?.method === 'DELETE' ? json(detail([photo('f1')])) : undefined))
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    await wrapper.findAll('[data-test="product-photo-remove"]')[1]?.trigger('click')
    await flushPromises()
    expect(fetchFn.mock.calls.some(([url, init]) => url === '/api/admin/products/p1/photos/f2' && init?.method === 'DELETE')).toBe(true)
    expect(wrapper.findAll('[data-test="product-photo-item"]')).toHaveLength(1)
  })

  it('makes a photo first through reorder', async () => {
    const fetchFn = stubApi((url, init) => (url === '/api/admin/products/p1/photos/order' && init?.method === 'PUT' ? json(detail([photo('f2'), photo('f1')])) : undefined))
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    await wrapper.find('[data-test="product-photo-first"]').trigger('click')
    await flushPromises()
    const call = fetchFn.mock.calls.find(([url]) => url === '/api/admin/products/p1/photos/order')
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ ids: ['f2', 'f1'] })
    expect(wrapper.find('[data-test="product-photo-item"] img').attributes('src')).toBe('/api/files/products/f2/thumb')
  })

  it('shows a translated error when reorder fails and keeps the order', async () => {
    stubApi((url) => (url === '/api/admin/products/p1/photos/order' ? json({ code: 'product.photo_reorder_mismatch', message: 'x', fields: { ids: 'mismatch' } }, 422) : undefined))
    const wrapper = await mountPage(ProductFormPage, '/admin/products/p1')
    await wrapper.find('[data-test="product-photo-first"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="product-photo-error"]').text()).toBe('The photos changed. Reload the page and try again.')
    expect(wrapper.find('[data-test="product-photo-item"] img').attributes('src')).toBe('/api/files/products/f1/thumb')
  })
})
