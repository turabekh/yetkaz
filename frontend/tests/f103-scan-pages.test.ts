// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import BarcodeScanner from '../src/ui/base/BarcodeScanner.vue'
import ScanPage from '../src/ui/admin/ScanPage.vue'
import ProductFormPage from '../src/ui/admin/ProductFormPage.vue'
import { messages } from '../src/core/i18n'
import { CameraError, type BarcodeReader } from '../src/core/scanner/camera'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const summary = { id: 'p1', name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg', step: '0.500', price: 12000, active: true, barcodes: ['0042'] }

function detail(barcodes: string[]) {
  return {
    ...summary,
    category_id: null,
    is_weighed: false,
    last_cost: null,
    shelf_location: null,
    track_expiry: false,
    low_stock_threshold: null,
    search_text: 'olma',
    photo: null,
    photos: [],
    aliases: [],
    barcodes
  }
}

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubApi(handler: Handler) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = handler(url, init)
    if (handled) return handled
    if (url === '/api/admin/categories') return json({ items: [] })
    return json({ code: 'internal', message: 'x', fields: null }, 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const notFound = () => json({ code: 'barcode.not_found', message: 'x', fields: null }, 404)

async function mountPage(component: unknown, path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/scan', name: 'admin-scan', component: empty },
      { path: '/admin/products', name: 'admin-products', component: empty },
      { path: '/admin/products/new', name: 'admin-product-new', component: empty },
      { path: '/admin/products/:id', name: 'admin-product-edit', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof ScanPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

async function scanManually(wrapper: Awaited<ReturnType<typeof mountPage>>['wrapper'], code: string) {
  await wrapper.find('[data-test="scanner-manual"]').setValue(code)
  await wrapper.find('[data-test="scanner-manual"]').trigger('keydown', { key: 'Enter' })
  await flushPromises()
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('barcode scanner component', () => {
  function mountScanner(readerFactory?: () => BarcodeReader | null) {
    return mount(BarcodeScanner, {
      attachTo: document.body,
      props: readerFactory ? { readerFactory } : {},
      global: { plugins: [createI18n({ legacy: false, locale: 'en', messages }), [Quasar, {}]], stubs: { 'q-icon': true } }
    })
  }

  it('emits the trimmed manual code', async () => {
    const wrapper = mountScanner()
    await wrapper.find('[data-test="scanner-manual"]').setValue(' 0042 ')
    await wrapper.find('[data-test="scanner-manual"]').trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('scanned')).toEqual([['0042']])
  })

  it('shows the permission message when the camera is denied', async () => {
    const reader: BarcodeReader = { kind: 'native', start: vi.fn().mockRejectedValue(new CameraError('denied')), stop: vi.fn() }
    const wrapper = mountScanner(() => reader)
    await wrapper.find('[data-test="scanner-start"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="scanner-camera-error"]').text()).toBe(messages.en.scanner.denied)
    expect(wrapper.find('[data-test="scanner-start"]').exists()).toBe(true)
  })

  it('shows the unsupported message when no camera reader exists', async () => {
    const wrapper = mountScanner(() => null)
    await wrapper.find('[data-test="scanner-start"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="scanner-camera-error"]').text()).toContain('USB scanner')
  })

  it('emits a camera read and stops the camera', async () => {
    const stop = vi.fn()
    const reader: BarcodeReader = {
      kind: 'native',
      start: vi.fn(async (_video, onCode) => {
        onCode('4780000000017')
      }),
      stop
    }
    const wrapper = mountScanner(() => reader)
    await wrapper.find('[data-test="scanner-start"]').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('scanned')).toEqual([['4780000000017']])
    expect(stop).toHaveBeenCalled()
  })

  function pendingReader() {
    let finish: () => void = () => undefined
    let onCodeRef: ((code: string) => void) | null = null
    const stop = vi.fn()
    const reader: BarcodeReader = {
      kind: 'native',
      start: vi.fn((_video, onCode) => {
        onCodeRef = onCode
        return new Promise<void>((done) => {
          finish = done
        })
      }),
      stop
    }
    return { reader, stop, finish: () => finish(), onCode: () => onCodeRef }
  }

  it('stops the reader again when Stop is pressed while the start is pending', async () => {
    const pending = pendingReader()
    const wrapper = mountScanner(() => pending.reader)
    await wrapper.find('[data-test="scanner-start"]').trigger('click')
    await wrapper.find('[data-test="scanner-stop"]').trigger('click')
    const callsAfterStop = pending.stop.mock.calls.length
    pending.finish()
    await flushPromises()
    expect(pending.stop.mock.calls.length).toBeGreaterThan(callsAfterStop)
    expect(wrapper.find('[data-test="scanner-start"]').exists()).toBe(true)
    expect(wrapper.emitted('scanned')).toBeUndefined()
  })

  it('stops the reader when unmounted while the start is pending', async () => {
    const pending = pendingReader()
    const wrapper = mountScanner(() => pending.reader)
    await wrapper.find('[data-test="scanner-start"]').trigger('click')
    wrapper.unmount()
    expect(pending.stop).toHaveBeenCalledTimes(1)
    pending.finish()
    await flushPromises()
    expect(pending.stop).toHaveBeenCalledTimes(2)
  })

  it('stops a running reader on unmount', async () => {
    const stop = vi.fn()
    const reader: BarcodeReader = { kind: 'zxing', start: vi.fn().mockResolvedValue(undefined), stop }
    const wrapper = mountScanner(() => reader)
    await wrapper.find('[data-test="scanner-start"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="scanner-stop"]').exists()).toBe(true)
    wrapper.unmount()
    expect(stop).toHaveBeenCalledTimes(1)
  })

  it('has no nested form and emits from the Find button', async () => {
    const wrapper = mountScanner()
    expect(wrapper.find('form').exists()).toBe(false)
    await wrapper.find('[data-test="scanner-manual"]').setValue('0042')
    await wrapper.find('[data-test="scanner-manual-submit"]').trigger('click')
    expect(wrapper.emitted('scanned')).toEqual([['0042']])
  })

  it('accepts a USB scanner as fast keyboard input', async () => {
    vi.useFakeTimers()
    const wrapper = mountScanner()
    for (const key of [...'12345678', 'Enter']) {
      window.dispatchEvent(new KeyboardEvent('keydown', { key }))
      vi.advanceTimersByTime(5)
    }
    expect(wrapper.emitted('scanned')).toEqual([['12345678']])
    wrapper.unmount()
  })
})

describe('scan page', () => {
  it('shows a known product with an Open button', async () => {
    const fetchFn = stubApi((url) => (url === '/api/staff/barcodes/a%2F42' ? json({ product: summary }) : undefined))
    const { wrapper, router } = await mountPage(ScanPage, '/admin/scan')
    await scanManually(wrapper, 'a/42')
    expect(fetchFn.mock.calls.map(([url]) => url)).toContain('/api/staff/barcodes/a%2F42')
    expect(wrapper.find('[data-test="scan-product-name"]').text()).toBe('Olma')
    expect(wrapper.find('[data-test="scan-known"]').text()).toContain('Active')
    await wrapper.find('[data-test="scan-open"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/products/p1')
  })

  it('offers create for an unknown code with the code prefilled', async () => {
    stubApi((url) => (url.startsWith('/api/staff/barcodes/') ? notFound() : undefined))
    const { wrapper, router } = await mountPage(ScanPage, '/admin/scan')
    await scanManually(wrapper, '999123')
    expect(wrapper.find('[data-test="scan-unknown-text"]').text()).toBe('No product has code 999123')
    await wrapper.find('[data-test="scan-create"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/products/new?barcode=999123')
  })

  it('attaches an unknown code to a searched product', async () => {
    const fetchFn = stubApi((url, init) => {
      if (url.startsWith('/api/staff/barcodes/')) return notFound()
      if (url.startsWith('/api/admin/products?')) return json({ items: [detail([])], total: 1, limit: 20, offset: 0 })
      if (url === '/api/admin/products/p1/barcodes' && init?.method === 'POST') return json(detail(['999123']), 201)
      return undefined
    })
    const { wrapper } = await mountPage(ScanPage, '/admin/scan')
    await scanManually(wrapper, '999123')
    await wrapper.find('[data-test="scan-attach-open"]').trigger('click')
    vi.useFakeTimers()
    await wrapper.find('[data-test="scan-search"]').setValue('olma')
    vi.advanceTimersByTime(300)
    vi.useRealTimers()
    await flushPromises()
    expect(wrapper.findAll('[data-test="scan-result"]')).toHaveLength(1)
    await wrapper.find('[data-test="scan-attach-one"]').trigger('click')
    await flushPromises()
    const post = fetchFn.mock.calls.find(([, init]) => init?.method === 'POST')
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ code: '999123' })
    expect(wrapper.find('[data-test="scan-attached"]').text()).toBe('Barcode attached.')
    expect(wrapper.find('[data-test="scan-product-name"]').text()).toBe('Olma')
  })

  it('keeps the unknown state and shows the error when attach fails', async () => {
    stubApi((url, init) => {
      if (url.startsWith('/api/staff/barcodes/')) return notFound()
      if (url.startsWith('/api/admin/products?')) return json({ items: [detail([])], total: 1, limit: 20, offset: 0 })
      if (init?.method === 'POST') return json({ code: 'product.barcode_taken', message: 'x', fields: { code: 'taken' } }, 409)
      return undefined
    })
    const { wrapper } = await mountPage(ScanPage, '/admin/scan')
    await scanManually(wrapper, '999123')
    await wrapper.find('[data-test="scan-attach-open"]').trigger('click')
    vi.useFakeTimers()
    await wrapper.find('[data-test="scan-search"]').setValue('olma')
    vi.advanceTimersByTime(300)
    vi.useRealTimers()
    await flushPromises()
    await wrapper.find('[data-test="scan-attach-one"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="scan-attach-error"]').text()).toBe(messages.en.errors.product.barcode_taken)
    expect(wrapper.find('[data-test="scan-unknown"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="scan-attach-one"]').attributes('disabled')).toBeUndefined()
  })

  it('shows an error with retry when lookup fails', async () => {
    stubApi(() => undefined)
    const { wrapper } = await mountPage(ScanPage, '/admin/scan')
    await scanManually(wrapper, '999123')
    expect(wrapper.find('[data-test="scan-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="scan-retry"]').exists()).toBe(true)
  })
})

describe('product form barcodes', () => {
  it('prefills the barcode from the query and sends it on create', async () => {
    const fetchFn = stubApi((url, init) => (url === '/api/admin/products' && init?.method === 'POST' ? json(detail(['999123']), 201) : undefined))
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/new?barcode=999123')
    expect(wrapper.findAll('[data-test="product-barcode"]').map((chip) => chip.text())).toEqual(['999123'])
    await wrapper.find('[data-test="product-barcode-input"]').setValue('4780000000017')
    await wrapper.find('[data-test="product-barcode-add"]').trigger('click')
    await wrapper.find('[data-test="product-name-uz"]').setValue('Olma')
    await wrapper.find('[data-test="product-name-ru"]').setValue('Яблоко')
    await wrapper.find('[data-test="product-price"]').setValue('12000')
    await wrapper.find('[data-test="product-form"]').trigger('submit')
    await flushPromises()
    const post = fetchFn.mock.calls.find(([, init]) => init?.method === 'POST')
    expect(JSON.parse(String(post?.[1]?.body)).barcodes).toEqual(['999123', '4780000000017'])
  })

  it('adds a code from the scanner box without saving the product', async () => {
    const fetchFn = stubApi((url, init) => (url === '/api/admin/products/p1' && (!init?.method || init.method === 'GET') ? json(detail(['0042'])) : undefined))
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/p1')
    await wrapper.find('[data-test="product-barcode-scan"]').trigger('click')
    const box = wrapper.find('[data-test="scanner-manual"]')
    await box.setValue('4780000000017')
    await box.trigger('keydown', { key: 'Enter' })
    await flushPromises()
    expect(wrapper.findAll('[data-test="product-barcode"]').map((chip) => chip.text())).toEqual(['0042', '4780000000017'])
    await wrapper.find('[data-test="product-barcode-scan"]').trigger('click')
    await wrapper.find('[data-test="scanner-manual"]').setValue('555')
    await wrapper.find('[data-test="scanner-manual-submit"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="product-barcode"]').map((chip) => chip.text())).toEqual(['0042', '4780000000017', '555'])
    expect(fetchFn.mock.calls.some(([, init]) => init?.method === 'POST' || init?.method === 'PATCH')).toBe(false)
  })

  it('keeps an invalid barcode draft and shows why', async () => {
    stubApi(() => undefined)
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/new')
    const input = wrapper.find('[data-test="product-barcode-input"]')
    await input.setValue('a b')
    await wrapper.find('[data-test="product-barcode-add"]').trigger('click')
    expect(wrapper.find('[data-test="product-barcode-input-error"]').text()).toBe(messages.en.errors.product.barcode_invalid)
    expect((input.element as HTMLInputElement).value).toBe('a b')
    expect(wrapper.findAll('[data-test="product-barcode"]')).toHaveLength(0)
  })

  it('removes a barcode chip and shows the taken error from the server', async () => {
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/products/p1' && (!init?.method || init.method === 'GET')) return json(detail(['0042', '4780']))
      if (init?.method === 'PATCH') return json({ code: 'product.barcode_taken', message: 'x', fields: { barcodes: 'taken' } }, 409)
      return undefined
    })
    const { wrapper } = await mountPage(ProductFormPage, '/admin/products/p1')
    await wrapper.findAll('[data-test="product-barcode-remove"]')[0]?.trigger('click')
    expect(wrapper.findAll('[data-test="product-barcode"]').map((chip) => chip.text())).toEqual(['4780'])
    await wrapper.find('[data-test="product-form"]').trigger('submit')
    await flushPromises()
    const patch = fetchFn.mock.calls.find(([, init]) => init?.method === 'PATCH')
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ barcodes: ['4780'] })
    expect(wrapper.find('[data-test="product-barcodes-error"]').text()).toBe(messages.en.errors.product.barcode_taken)
  })
})
