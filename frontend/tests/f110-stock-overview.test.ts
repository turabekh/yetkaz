// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import StockPage from '../src/ui/admin/stock/StockPage.vue'
import ProductHistoryPage from '../src/ui/admin/stock/ProductHistoryPage.vue'
import { messages } from '../src/core/i18n'
import { stockOverviewQueryString } from '../src/core/api/stockOverview'
import { documentMessage, signedQtyText } from '../src/core/domain/stockOverview'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const summary = { products: 40, low: 5, out: 2, negative: 1, stock_value: 18450000, products_without_cost: 3 }
const row = (over: Record<string, unknown>) => ({
  product_id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', shelf_location: 'A-03', on_hand: '86.500', reserved: '6.000',
  available: '80.500', threshold: '20.000', effective_threshold: '20.000', value: 432500, status: 'in', ...over
})
const rows = [
  row({}),
  row({ product_id: 'p2', name_uz: 'Shakar', unit: 'kg', status: 'low' }),
  row({ product_id: 'p3', name_uz: 'Sut', unit: 'piece', on_hand: '0.000', reserved: '0.000', available: '0.000', value: 0, status: 'out' }),
  row({ product_id: 'p4', name_uz: 'Mol goʻshti', on_hand: '-1.200', available: '-1.200', reserved: '0.000', value: null, status: 'negative' })
]

const movement = (id: string, over: Record<string, unknown>) => ({
  id, created_at: '2026-11-18T05:30:00Z', type: 'receipt', qty: '10.000', balance_after: '12.500', unit_cost: 5000, expiry_date: null, note: null,
  user: { id: 'u1', username: 'ali' }, document: { kind: 'receipt', id: 'r1', number: 12, ref_type: 'receipt', label: 'Receipt', link: '/admin/receipts/r1' }, ...over
})
const product = { id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', on_hand: '12.500' }

type Handler = (url: string) => Response | undefined

function stubApi(handler: Handler = () => undefined) {
  const fetchFn = vi.fn(async (url: string) => {
    const handled = handler(url)
    if (handled) return handled
    if (url === '/api/admin/categories') return json({ items: [] })
    if (url.startsWith('/api/admin/stock?')) return json({ summary, items: rows, next_cursor: null })
    if (url.startsWith('/api/admin/stock/p1/movements?')) return json({ product, items: [movement('m1', {})], next_cursor: null })
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const stockCalls = (fetchFn: ReturnType<typeof stubApi>) =>
  fetchFn.mock.calls.map(([url]) => url).filter((url) => url.startsWith('/api/admin/stock?'))

async function mountPage(component: unknown, path: string) {
  setActivePinia(createPinia())
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/stock', name: 'admin-stock', component: empty },
      { path: '/admin/stock/adjust', name: 'admin-stock-adjust', component: empty },
      { path: '/admin/stock/:productId/history', name: 'admin-stock-history', component: empty },
      { path: '/admin/stocktakes', name: 'admin-stocktakes', component: empty },
      { path: '/admin/stocktakes/:id', name: 'admin-stocktake', component: empty },
      { path: '/admin/receipts', name: 'admin-receipts', component: empty },
      { path: '/admin/receipts/:id', name: 'admin-receipt', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof StockPage, {
    attachTo: document.body,
    global: {
      plugins: [createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), router, [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('stock overview core', () => {
  it('builds the list query with filter, trimmed search, category and cursor', () => {
    expect(stockOverviewQueryString({ filter: 'low', q: ' sut ', categoryId: 'c1', limit: 50, cursor: 'abc' })).toBe('filter=low&q=sut&category_id=c1&limit=50&cursor=abc')
    expect(stockOverviewQueryString({ filter: 'all', q: '', categoryId: null, limit: 50, cursor: null })).toBe('filter=all&limit=50')
  })

  it('formats signed quantities with a real minus and comma decimals', () => {
    expect(signedQtyText('10.000')).toBe('+10')
    expect(signedQtyText('-1.250')).toBe('−1,25')
    expect(documentMessage({ kind: 'stocktake', id: 's1', number: 3, ref_type: 'stocktake', label: 'x', link: null })).toEqual({ key: 'productHistory.documents.stocktake', params: { number: 3 } })
    expect(documentMessage({ kind: 'receipt', id: 'r1', number: null, ref_type: 'receipt', label: 'x', link: null })).toEqual({ key: 'productHistory.documentsUnnumbered.receipt', params: {} })
    expect(documentMessage({ kind: 'other', id: null, number: null, ref_type: 'pos_sale', label: 'x', link: null })).toEqual({ key: 'productHistory.documents.other', params: { ref: 'pos_sale' } })
  })
})

describe('stock page', () => {
  it('shows the summary tiles and chip counts', async () => {
    stubApi()
    const { wrapper } = await mountPage(StockPage, '/admin/stock')
    expect(wrapper.find('[data-test="tile-products"]').text()).toBe('40')
    expect(wrapper.find('[data-test="tile-low"]').text()).toBe('5')
    expect(wrapper.find('[data-test="tile-out"]').text()).toBe('2')
    expect(wrapper.find('[data-test="tile-value"]').text()).toContain('18 450 000')
    expect(wrapper.find('[data-test="tile-without-cost"]').text()).toBe('3 products have no cost')
    expect(wrapper.find('[data-test="stock-chip-all"]').text()).toBe('All')
    expect(wrapper.find('[data-test="stock-chip-low"]').text()).toBe('Low · 5')
    expect(wrapper.find('[data-test="stock-chip-out"]').text()).toBe('Out · 2')
    expect(wrapper.find('[data-test="stock-chip-negative"]').text()).toBe('Negative · 1')
    expect(wrapper.find('[data-test="stock-footnote"]').text()).toContain('Available = on hand − reserved')
  })

  it('renders every column with units, a status word for each status and a dash for a missing value', async () => {
    stubApi()
    const { wrapper } = await mountPage(StockPage, '/admin/stock')
    const tableRows = wrapper.findAll('[data-test="stock-row"]')
    expect(tableRows).toHaveLength(4)
    const first = tableRows[0]!
    expect(first.find('[data-test="stock-name"]').text()).toBe('Kartoshka')
    expect(first.find('[data-test="stock-shelf"]').text()).toBe('A-03')
    expect(first.find('[data-test="stock-on-hand"]').text()).toBe('86,5 kg')
    expect(first.find('[data-test="stock-reserved"]').text()).toBe('6 kg')
    expect(first.find('[data-test="stock-available"]').text()).toBe('80,5 kg')
    expect(first.find('[data-test="stock-threshold"]').text()).toBe('20 kg')
    expect(first.find('[data-test="stock-value"]').text()).toBe('432 500')
    expect(tableRows.map((item) => item.find('[data-test="stock-status"]').text())).toEqual(['In stock', 'Low', 'Out', 'Negative: count it'])
    expect(tableRows[3]!.find('[data-test="stock-on-hand"]').text()).toBe('−1,2 kg')
    expect(tableRows[3]!.find('[data-test="stock-value"]').text()).toBe('—')
    expect(tableRows[3]!.find('[data-test="stock-reserved"]').text()).toBe('0')
    const zero = tableRows[2]!
    expect(zero.find('[data-test="stock-on-hand"]').text()).toBe('0')
    expect(zero.find('[data-test="stock-available"]').text()).toBe('0')
    expect(zero.find('[data-test="stock-threshold"]').text()).toBe('20')
    expect(zero.find('[data-test="stock-value"]').text()).toBe('0')
    expect(first.find('[data-test="stock-name"]').attributes('href')).toBe('/admin/stock/p1/history')
  })

  it('shows the Uzbek negative status text from the artboard', async () => {
    stubApi()
    const { wrapper } = await mountPage(StockPage, '/admin/stock')
    ;(wrapper.vm.$i18n as unknown as { locale: string }).locale = 'uz'
    await flushPromises()
    expect(wrapper.findAll('[data-test="stock-status"]')[3]!.text()).toBe('Minus: sanang')
    expect(wrapper.find('[data-test="stock-search"]').attributes('placeholder')).toBe('Nomi yoki shtrix-kod')
  })

  it('sends the chosen filter to the API and marks the chip', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(StockPage, '/admin/stock')
    await wrapper.find('[data-test="stock-chip-negative"]').trigger('click')
    await flushPromises()
    expect(stockCalls(fetchFn).at(-1)).toBe('/api/admin/stock?filter=negative&limit=50')
    expect(wrapper.find('[data-test="stock-chip-negative"]').attributes('aria-pressed')).toBe('true')
    await wrapper.find('[data-test="stock-chip-low"]').trigger('click')
    await flushPromises()
    expect(stockCalls(fetchFn).at(-1)).toBe('/api/admin/stock?filter=low&limit=50')
  })

  it('debounces search and sends only the last text', async () => {
    const fetchFn = stubApi()
    const { wrapper } = await mountPage(StockPage, '/admin/stock')
    vi.useFakeTimers()
    const before = stockCalls(fetchFn).length
    await wrapper.find('[data-test="stock-search"]').setValue('su')
    await wrapper.find('[data-test="stock-search"]').setValue('sut')
    vi.advanceTimersByTime(200)
    expect(stockCalls(fetchFn)).toHaveLength(before)
    vi.advanceTimersByTime(200)
    vi.useRealTimers()
    await flushPromises()
    expect(stockCalls(fetchFn)).toHaveLength(before + 1)
    expect(stockCalls(fetchFn).at(-1)).toBe('/api/admin/stock?filter=all&q=sut&limit=50')
  })

  it('loads more rows with the cursor and shows a failure without dropping rows', async () => {
    let page = 0
    const fetchFn = stubApi((url) => {
      if (!url.startsWith('/api/admin/stock?')) return undefined
      page += 1
      if (page === 1) return json({ summary, items: rows.slice(0, 2), next_cursor: 'c2' })
      if (page === 2) return fail('internal', 500)
      return json({ summary, items: rows.slice(2), next_cursor: null })
    })
    const { wrapper } = await mountPage(StockPage, '/admin/stock')
    await wrapper.find('[data-test="stock-more"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="stock-more-error"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-test="stock-row"]')).toHaveLength(2)
    await wrapper.find('[data-test="stock-more"]').trigger('click')
    await flushPromises()
    expect(stockCalls(fetchFn).at(-1)).toBe('/api/admin/stock?filter=all&limit=50&cursor=c2')
    expect(wrapper.findAll('[data-test="stock-row"]')).toHaveLength(4)
    expect(wrapper.find('[data-test="stock-more"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="stock-more-error"]').exists()).toBe(false)
  })

  it('shows an error with retry when the list fails', async () => {
    let failing = true
    stubApi((url) => (url.startsWith('/api/admin/stock?') && failing ? fail('internal', 500) : undefined))
    const { wrapper } = await mountPage(StockPage, '/admin/stock')
    expect(wrapper.find('[data-test="stock-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="stock-row"]').exists()).toBe(false)
    failing = false
    await wrapper.find('[data-test="stock-error"] button').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="stock-row"]')).toHaveLength(4)
  })

  it('shows the empty state for a filter with no products', async () => {
    stubApi((url) => (url.startsWith('/api/admin/stock?') ? json({ summary, items: [], next_cursor: null }) : undefined))
    const { wrapper } = await mountPage(StockPage, '/admin/stock')
    expect(wrapper.find('[data-test="stock-empty"]').text()).toContain('No products match this filter.')
  })

  it('opens the product history from a row and from the name', async () => {
    stubApi()
    const { wrapper, router } = await mountPage(StockPage, '/admin/stock')
    await wrapper.findAll('[data-test="stock-row"]')[1]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/stock/p2/history')
    await wrapper.findAll('[data-test="stock-name"]')[0]!.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/stock/p1/history')
  })

  it('header actions go to write-off, stocktake and receiving', async () => {
    stubApi()
    const { wrapper, router } = await mountPage(StockPage, '/admin/stock')
    expect(wrapper.find('[data-test="page-title"]').text()).toBe('Stock')
    await wrapper.find('[data-test="stock-writeoff"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/stock/adjust')
    await wrapper.find('[data-test="stock-stocktake"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/stocktakes')
    await wrapper.find('[data-test="stock-receive"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/receipts')
  })
})

describe('product history page', () => {
  it('lists movements with type, signed qty, balance, user, document link and note', async () => {
    stubApi((url) => url.startsWith('/api/admin/stock/p1/movements?')
      ? json({
        product,
        items: [
          movement('m3', { type: 'adjust', qty: '-0.500', balance_after: '12.500', note: 'Stocktake fix', user: null, document: { kind: 'stocktake', id: 's1', number: 3, ref_type: 'stocktake', label: 'Stocktake', link: '/admin/stocktakes/s1' } }),
          movement('m2', { type: 'writeoff', qty: '-1.000', balance_after: '13.000', document: { kind: 'writeoff', id: 'w1', number: null, ref_type: 'writeoff', label: 'Write-off', link: null } }),
          movement('m0', { type: 'return', qty: '1.000', balance_after: '14.000', document: { kind: 'other', id: null, number: null, ref_type: 'courier_return', label: 'courier_return', link: null } }),
          movement('m1', {})
        ],
        next_cursor: null
      })
      : undefined)
    const { wrapper, router } = await mountPage(ProductHistoryPage, '/admin/stock/p1/history')
    expect(wrapper.find('[data-test="page-title"]').text()).toBe('Kartoshka')
    expect(wrapper.find('[data-test="history-on-hand"]').text()).toBe('On hand: 12,5 kg')
    const items = wrapper.findAll('[data-test="history-row"]')
    expect(items.map((item) => item.find('[data-test="history-type"]').text())).toEqual(['Adjustment', 'Write-off', 'Return', 'Receipt'])
    expect(items.map((item) => item.find('[data-test="history-qty"]').text())).toEqual(['−0,5 kg', '−1 kg', '+1 kg', '+10 kg'])
    expect(items.map((item) => item.find('[data-test="history-balance"]').text())).toEqual(['12,5 kg', '13 kg', '14 kg', '12,5 kg'])
    expect(items.map((item) => item.find('[data-test="history-user"]').text())).toEqual(['System', 'ali', 'ali', 'ali'])
    expect(items[0]!.find('[data-test="history-note"]').text()).toBe('Stocktake fix')
    expect(items[0]!.find('[data-test="history-date"]').text()).toContain('10:30')
    const stocktakeLink = items[0]!.find('a[data-test="history-document"]')
    expect(stocktakeLink.text()).toBe('Stocktake #3')
    expect(stocktakeLink.attributes('href')).toBe('/admin/stocktakes/s1')
    expect(items[1]!.find('a[data-test="history-document"]').exists()).toBe(false)
    expect(items[1]!.find('[data-test="history-document"]').text()).toBe('Write-off')
    expect(items[2]!.find('a[data-test="history-document"]').exists()).toBe(false)
    expect(items[2]!.find('[data-test="history-document"]').text()).toBe('Document: courier_return')
    expect(items[3]!.find('a[data-test="history-document"]').text()).toBe('Receipt #12')
    expect(items[3]!.find('a[data-test="history-document"]').attributes('href')).toBe('/admin/receipts/r1')
    await stocktakeLink.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/stocktakes/s1')
  })

  it('pages with the cursor and keeps rows after a failed page', async () => {
    let page = 0
    const urls: string[] = []
    stubApi((url) => {
      if (!url.startsWith('/api/admin/stock/p1/movements?')) return undefined
      urls.push(url)
      page += 1
      if (page === 1) return json({ product, items: [movement('m2', {})], next_cursor: '7' })
      if (page === 2) return fail('internal', 500)
      return json({ product, items: [movement('m1', { balance_after: '2.500' })], next_cursor: null })
    })
    const { wrapper } = await mountPage(ProductHistoryPage, '/admin/stock/p1/history')
    await wrapper.find('[data-test="history-more"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="history-more-error"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-test="history-row"]')).toHaveLength(1)
    await wrapper.find('[data-test="history-more"]').trigger('click')
    await flushPromises()
    expect(urls.at(-1)).toBe('/api/admin/stock/p1/movements?limit=50&cursor=7')
    expect(wrapper.findAll('[data-test="history-balance"]').map((item) => item.text())).toEqual(['12,5 kg', '2,5 kg'])
    expect(wrapper.find('[data-test="history-more"]').exists()).toBe(false)
  })

  it('shows an error for an unknown product and the empty state for no movements', async () => {
    stubApi((url) => (url.startsWith('/api/admin/stock/p9/') ? fail('inventory.product_not_found', 404) : url.startsWith('/api/admin/stock/p1/') ? json({ product, items: [], next_cursor: null }) : undefined))
    const missing = await mountPage(ProductHistoryPage, '/admin/stock/p9/history')
    expect(missing.wrapper.find('[data-test="history-error"]').exists()).toBe(true)
    missing.wrapper.unmount()
    const empty = await mountPage(ProductHistoryPage, '/admin/stock/p1/history')
    expect(empty.wrapper.find('[data-test="history-empty"]').text()).toContain('No movements for this product yet.')
  })
})
