// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import StockAdjustPage from '../src/ui/admin/stock/StockAdjustPage.vue'
import { messages } from '../src/core/i18n'
import { hasMessage } from '../src/core/i18n/keys'
import { onHandAfter, qtyProblem, signedChange } from '../src/core/domain/stockChange'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const product = {
  id: 'p1', category_id: null, name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg', step: '0.500', is_weighed: true, price: 12000,
  last_cost: 9000, shelf_location: null, track_expiry: false, low_stock_threshold: null, active: true, search_text: 'olma',
  photo: null, photos: [], aliases: [], barcodes: ['0042']
}
const other = { ...product, id: 'p2', name_uz: 'Non', name_ru: 'Хлеб', unit: 'piece', step: '1', is_weighed: false, barcodes: ['0099'] }

function doc(id: string, qty: string, kind = 'writeoff', reason: string | null = 'damaged') {
  return { id, kind, product_id: 'p1', qty, reason, note: null, created_by: 'u1', created_at: '2026-11-18T08:00:00Z', name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg' }
}
const level = (id: string, onHand: string, available = onHand) => ({ product_id: id, on_hand: onHand, reserved: '0.000', available })

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubApi(handler: Handler = () => undefined) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = handler(url, init)
    if (handled) return handled
    if (url.startsWith('/api/admin/stock/documents')) return json({ items: [], next_cursor: null })
    if (url === '/api/admin/stock/levels/p1') return json(level('p1', '10.000', '9.000'))
    if (url === '/api/admin/stock/levels/p2') return json(level('p2', '5.000'))
    if (url === '/api/admin/products/p1') return json(product)
    if (url === '/api/admin/products/p2') return json(other)
    if (url === '/api/staff/barcodes/0042') return json({ product })
    if (url === '/api/staff/barcodes/0099') return json({ product: other })
    if (url.startsWith('/api/staff/barcodes/')) return fail('barcode.not_found', 404)
    if (url.startsWith('/api/admin/products?')) return json({ items: [product], total: 1, limit: 20, offset: 0 })
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function bodiesTo(fetchFn: ReturnType<typeof stubApi>, path: string): unknown[] {
  return fetchFn.mock.calls.filter(([url, init]) => url === path && init?.method === 'POST').map(([, init]) => JSON.parse(String(init?.body)))
}

async function mountPage(path = '/admin/stock/adjust', locale = 'en') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/scan', name: 'admin-scan', component: empty },
      { path: '/admin/stock/adjust', name: 'admin-stock-adjust', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(StockAdjustPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

type Wrapper = Awaited<ReturnType<typeof mountPage>>

async function scan(wrapper: Wrapper, code: string) {
  await wrapper.find('[data-test="scanner-manual"]').setValue(code)
  await wrapper.find('[data-test="scanner-manual"]').trigger('keydown', { key: 'Enter' })
}

async function fill(wrapper: Wrapper, qty: string, note = '') {
  await wrapper.find('[data-test="stock-qty"]').setValue(qty)
  await wrapper.find('[data-test="stock-note"]').setValue(note)
}

async function click(wrapper: Wrapper, test: string) {
  await wrapper.find(`[data-test="${test}"]`).trigger('click')
  await flushPromises()
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('stock change helpers and catalogues', () => {
  it('validates quantities against the unit step only for non-weighed products', () => {
    expect(qtyProblem('1.2', '0.500', true)).toBeNull()
    expect(qtyProblem('0.137', '0.500', true)).toBeNull()
    expect(qtyProblem('0', '0.500', true)).toBe('qty_invalid')
    expect(qtyProblem('1.2345', '0.500', true)).toBe('qty_invalid')
    expect(qtyProblem('1.5', '1', false)).toBe('qty_step')
    expect(qtyProblem('1.5', '0.500')).toBeNull()
    expect(qtyProblem('1,5', '0.500')).toBeNull()
    expect(qtyProblem('1.2', '0.500')).toBe('qty_step')
    expect(qtyProblem('0', '1')).toBe('qty_invalid')
    expect(qtyProblem('-1', '1')).toBe('qty_invalid')
    expect(qtyProblem('1.2345', '0.001')).toBe('qty_invalid')
    expect(qtyProblem('abc', '1')).toBe('qty_invalid')
  })

  it('signs the change and derives on hand before', () => {
    expect(signedChange('writeoff', 'up', '2')).toBe('-2')
    expect(signedChange('adjust', 'down', '1.5')).toBe('-1.5')
    expect(signedChange('adjust', 'up', '1.5')).toBe('1.5')
    expect(onHandAfter('10.000', '-2.000')).toBe('8')
  })

  it('translates every stock and inventory error code and all labels in uz ru en', () => {
    const codes = ['stock.note_required', 'stock.note_too_long', 'stock.qty_invalid', 'stock.reason_invalid', 'stock.invalid_cursor', 'inventory.product_not_found', 'inventory.negative_not_allowed']
    const keys = ['adminNav.stockAdjust', 'productsAdmin.writeOffAdjust', 'stockAdjust.reasons.damaged', 'stockAdjust.reasons.expired', 'stockAdjust.reasons.lost', 'stockAdjust.reasons.other', 'stockAdjust.problems.qty_step']
    for (const locale of ['uz', 'ru', 'en'] as const) {
      for (const code of codes) expect(hasMessage(messages[locale], `errors.${code}`), `${locale} ${code}`).toBe(true)
      for (const key of keys) expect(hasMessage(messages[locale], key), `${locale} ${key}`).toBe(true)
    }
  })
})

describe('stock adjust page', () => {
  it('picks a product by scan and queues rapid scans in order', async () => {
    const fetchFn = stubApi()
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="stock-no-product"]').exists()).toBe(true)
    await scan(wrapper, '0042')
    await scan(wrapper, '0099')
    await flushPromises()
    expect(wrapper.find('[data-test="stock-product-name"]').text()).toBe('Non')
    const lookups = fetchFn.mock.calls.map(([url]) => url).filter((url) => url.startsWith('/api/staff/barcodes/'))
    expect(lookups).toEqual(['/api/staff/barcodes/0042', '/api/staff/barcodes/0099'])
  })

  it('shows an unknown barcode message', async () => {
    stubApi()
    const wrapper = await mountPage()
    await scan(wrapper, '7777')
    await flushPromises()
    expect(wrapper.find('[data-test="stock-unknown"]').text()).toContain('7777')
    expect(wrapper.find('[data-test="stock-product"]').exists()).toBe(false)
  })

  it('picks a product from search', async () => {
    vi.useFakeTimers()
    stubApi()
    const wrapper = await mountPage()
    await wrapper.find('[data-test="stock-search"]').setValue('olm')
    await vi.advanceTimersByTimeAsync(300)
    await flushPromises()
    await click(wrapper, 'stock-search-pick')
    expect(wrapper.find('[data-test="stock-product-name"]').text()).toBe('Olma')
    expect(wrapper.find('[data-test="stock-form"]').exists()).toBe(true)
  })

  it('prefills the product from ?product=', async () => {
    stubApi()
    const wrapper = await mountPage('/admin/stock/adjust?product=p1')
    expect(wrapper.find('[data-test="stock-product-name"]').text()).toBe('Olma')
  })

  it('writes off with a reason through confirm and shows before and after', async () => {
    const fetchFn = stubApi((url, init) =>
      url === '/api/admin/stock/writeoffs' && init?.method === 'POST'
        ? json({ document: doc('d1', '-1.500'), level: { product_id: 'p1', on_hand: '8.500', reserved: '0.000', available: '8.500' } }, 201)
        : undefined
    )
    const wrapper = await mountPage('/admin/stock/adjust?product=p1')
    await click(wrapper, 'stock-reason-damaged')
    await fill(wrapper, '1,5')
    await click(wrapper, 'stock-review')
    expect(wrapper.find('[data-test="stock-confirm-change"]').text()).toContain('-1,5 kg')
    expect(wrapper.find('[data-test="stock-confirm-reason"]').text()).toContain('Damaged')
    expect(bodiesTo(fetchFn, '/api/admin/stock/writeoffs')).toEqual([])
    await click(wrapper, 'stock-submit')
    expect(bodiesTo(fetchFn, '/api/admin/stock/writeoffs')).toEqual([{ product_id: 'p1', qty: '1.5', reason: 'damaged', note: null }])
    expect(wrapper.find('[data-test="stock-before-after"]').text()).toBe('On hand: 10 kg → 8,5 kg')
    expect(wrapper.findAll('[data-test="stock-document"]')).toHaveLength(1)
  })

  it('adjust down sends a negative qty with the note', async () => {
    const fetchFn = stubApi((url, init) =>
      url === '/api/admin/stock/adjustments' && init?.method === 'POST'
        ? json({ document: doc('d2', '-2.000', 'adjustment', null), level: level('p1', '8.000') }, 201)
        : undefined
    )
    const wrapper = await mountPage('/admin/stock/adjust?product=p1')
    await click(wrapper, 'stock-mode-adjust')
    await click(wrapper, 'stock-direction-down')
    await fill(wrapper, '2', 'Recount')
    await click(wrapper, 'stock-review')
    await click(wrapper, 'stock-submit')
    expect(bodiesTo(fetchFn, '/api/admin/stock/adjustments')).toEqual([{ product_id: 'p1', qty: '-2', note: 'Recount' }])
    expect(wrapper.find('[data-test="stock-before-after"]').text()).toBe('On hand: 10 kg → 8 kg')
  })

  it('requires a note for reason other and for every adjustment, and the step', async () => {
    const fetchFn = stubApi()
    const wrapper = await mountPage('/admin/stock/adjust?product=p2')
    await click(wrapper, 'stock-reason-other')
    await fill(wrapper, '1.5')
    await click(wrapper, 'stock-review')
    expect(wrapper.find('[data-test="stock-problem-note_required"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="stock-problem-qty_step"]').text()).toContain('1 pcs')
    expect(wrapper.find('[data-test="stock-confirm"]').exists()).toBe(false)
    await click(wrapper, 'stock-reason-lost')
    await fill(wrapper, '1')
    expect(wrapper.find('[data-test="stock-problems"]').exists()).toBe(false)
    await click(wrapper, 'stock-mode-adjust')
    await click(wrapper, 'stock-review')
    expect(wrapper.find('[data-test="stock-problem-note_required"]').exists()).toBe(true)
    expect(fetchFn.mock.calls.filter(([, init]) => init?.method === 'POST')).toEqual([])
  })

  it('translates a failed submit and keeps the confirm step', async () => {
    stubApi((url) => (url === '/api/admin/stock/writeoffs' ? fail('inventory.negative_not_allowed', 409) : undefined))
    const wrapper = await mountPage('/admin/stock/adjust?product=p1')
    await click(wrapper, 'stock-reason-expired')
    await fill(wrapper, '1')
    await click(wrapper, 'stock-review')
    await click(wrapper, 'stock-submit')
    expect(wrapper.find('[data-test="stock-error"]').text()).toContain('Stock would go below zero')
    expect(wrapper.find('[data-test="stock-success"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="stock-submit"]').attributes('disabled')).toBeUndefined()
  })

  it('lists recent documents with paging and shows the list error state', async () => {
    const fetchFn = stubApi((url) => {
      if (url === '/api/admin/stock/documents?limit=20') return json({ items: [doc('d1', '-1.000')], next_cursor: 'd1' })
      if (url === '/api/admin/stock/documents?limit=20&cursor=d1') return json({ items: [doc('d0', '2.000', 'adjustment', null)], next_cursor: null })
      return undefined
    })
    const wrapper = await mountPage()
    expect(wrapper.findAll('[data-test="stock-document"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="stock-document"]').text()).toContain('Olma')
    expect(wrapper.find('[data-test="stock-document"]').text()).toContain('Write-off')
    await click(wrapper, 'stock-load-more')
    expect(wrapper.findAll('[data-test="stock-document"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="stock-load-more"]').exists()).toBe(false)
    expect(fetchFn.mock.calls.some(([url]) => url === '/api/admin/stock/documents?limit=20&cursor=d1')).toBe(true)
  })

  it('shows empty and error states for the documents list', async () => {
    stubApi()
    const empty = await mountPage()
    expect(empty.find('[data-test="stock-documents-empty"]').exists()).toBe(true)
    empty.unmount()
    stubApi((url) => (url.startsWith('/api/admin/stock/documents') ? fail('internal', 500) : undefined))
    const broken = await mountPage()
    expect(broken.find('[data-test="stock-documents-error"]').exists()).toBe(true)
  })

  it('shows on hand and available when a product is chosen and before and after on confirm', async () => {
    stubApi()
    const wrapper = await mountPage('/admin/stock/adjust?product=p1')
    expect(wrapper.find('[data-test="stock-level"]').text()).toBe('On hand 10 kg, available 9 kg')
    await click(wrapper, 'stock-reason-damaged')
    await fill(wrapper, '2.5')
    await click(wrapper, 'stock-review')
    expect(wrapper.find('[data-test="stock-confirm-before-after"]').text()).toBe('On hand: 10 kg → 7,5 kg')
    expect(wrapper.text()).not.toContain('shown after you save')
  })

  it('shows a translated message when the level fails to load and retries', async () => {
    let broken = true
    stubApi((url) => (url === '/api/admin/stock/levels/p1' && broken ? fail('inventory.product_not_found', 404) : undefined))
    const wrapper = await mountPage('/admin/stock/adjust?product=p1')
    expect(wrapper.find('[data-test="stock-level-error"]').text()).toContain('Could not load stock. Product not found.')
    expect(wrapper.find('[data-test="stock-level"]').exists()).toBe(false)
    broken = false
    await click(wrapper, 'stock-level-retry')
    expect(wrapper.find('[data-test="stock-level"]').text()).toContain('On hand 10 kg')
  })

  it('names and units recent documents from the document itself, by locale', async () => {
    const fetchFn = stubApi((url) => (url === '/api/admin/stock/documents?limit=20' ? json({ items: [doc('d1', '-1.500')], next_cursor: null }) : undefined))
    const wrapper = await mountPage('/admin/stock/adjust?product=p2')
    expect(wrapper.find('[data-test="stock-product-name"]').text()).toBe('Non')
    expect(wrapper.find('[data-test="stock-document-qty"]').text()).toBe('-1,5 kg')
    expect(wrapper.find('[data-test="stock-document"]').text()).toContain('Olma')
    expect(fetchFn.mock.calls.some(([url]) => url === '/api/admin/products/p1')).toBe(false)
    wrapper.unmount()
    stubApi((url) => (url === '/api/admin/stock/documents?limit=20' ? json({ items: [doc('d1', '-1.500')], next_cursor: null }) : undefined))
    const ru = await mountPage('/admin/stock/adjust', 'ru')
    expect(ru.find('[data-test="stock-document"]').text()).toContain('Яблоко')
  })

  it('ignores a scan while submitting and shows the posted product unit', async () => {
    let release: (response: Response) => void = () => undefined
    const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/api/admin/stock/writeoffs' && init?.method === 'POST') return new Promise<Response>((resolve) => { release = resolve })
      if (url.startsWith('/api/admin/stock/documents')) return json({ items: [], next_cursor: null })
      if (url === '/api/admin/stock/levels/p1') return json(level('p1', '10.000'))
      if (url === '/api/admin/stock/levels/p2') return json(level('p2', '5.000'))
      if (url === '/api/admin/products/p1') return json(product)
      if (url === '/api/staff/barcodes/0099') return json({ product: other })
      return fail('internal', 500)
    })
    vi.stubGlobal('fetch', fetchFn)
    const wrapper = await mountPage('/admin/stock/adjust?product=p1')
    await click(wrapper, 'stock-reason-lost')
    await fill(wrapper, '1')
    await click(wrapper, 'stock-review')
    await wrapper.find('[data-test="stock-submit"]').trigger('click')
    await flushPromises()
    await scan(wrapper, '0099')
    await flushPromises()
    release(json({ document: doc('d1', '-1.000'), level: level('p1', '9.000') }, 201))
    await flushPromises()
    expect(wrapper.find('[data-test="stock-product-name"]').text()).toBe('Olma')
    expect(wrapper.find('[data-test="stock-before-after"]').text()).toBe('On hand: 10 kg → 9 kg')
  })

  it('accepts any 3-decimal weight for a weighed product but keeps the step for pieces', async () => {
    stubApi()
    const weighed = await mountPage('/admin/stock/adjust?product=p1')
    await click(weighed, 'stock-reason-damaged')
    await fill(weighed, '1.237')
    await click(weighed, 'stock-review')
    expect(weighed.find('[data-test="stock-problems"]').exists()).toBe(false)
    expect(weighed.find('[data-test="stock-confirm"]').exists()).toBe(true)
    weighed.unmount()
    stubApi()
    const pieces = await mountPage('/admin/stock/adjust?product=p2')
    await click(pieces, 'stock-reason-damaged')
    await fill(pieces, '1.5')
    await click(pieces, 'stock-review')
    expect(pieces.find('[data-test="stock-problem-qty_step"]').exists()).toBe(true)
    expect(pieces.find('[data-test="stock-confirm"]').exists()).toBe(false)
  })
})
