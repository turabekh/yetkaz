// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import ReportsPage from '../src/ui/admin/reports/ReportsPage.vue'
import { messages } from '../src/core/i18n'
import { createApiClient, filenameFromDisposition } from '../src/core/api/client'
import { reportCsvPath, reportsApi } from '../src/core/api/reports'
import { isRangeValid, presetRange, storeToday } from '../src/core/domain/reportRange'
import { visibleNav } from '../src/core/domain/adminNav'
import { revokeDelayMs } from '../src/ui/admin/reports/saveFile'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const range = { from: '2026-11-12', to: '2026-11-18' }
const totals = { sales_count: 3, lines: 5, qty: '7.500', revenue: 1250000, cost_known: 800000, margin: null, lines_without_cost: 2 }
const product = (over: Record<string, unknown>) => ({
  product_id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', qty: '2.500', revenue: 25000, cost_known: 15000, margin: 10000, lines: 2, lines_without_cost: 0, ...over
})
const reports: Record<string, unknown> = {
  'sales-by-day': {
    range,
    items: [
      { date: '2026-11-17', sales_count: 0, revenue: 0, cost_known: 0, margin: 0, lines: 0, lines_without_cost: 0 },
      { date: '2026-11-18', sales_count: 3, revenue: 1250000, cost_known: 800000, margin: null, lines: 5, lines_without_cost: 2 }
    ],
    totals
  },
  'sales-by-category': {
    range,
    items: [
      { category_id: 'c1', category_name_uz: 'Sabzavotlar', category_name_ru: 'Овощи', qty: '2.500', revenue: 1000000, cost_known: 700000, margin: 300000, lines: 3, lines_without_cost: 0 },
      { category_id: null, category_name_uz: null, category_name_ru: null, qty: '5.000', revenue: 250000, cost_known: 100000, margin: null, lines: 2, lines_without_cost: 2 }
    ],
    totals
  },
  'sales-by-product': { range, items: [product({}), product({ product_id: 'p2', name_uz: 'Sut', unit: 'piece', qty: '5.000', margin: null, lines_without_cost: 1 })], totals, next_cursor: '100' },
  'top-sellers': { range, by: 'revenue', items: [product({ product_id: 'p9', name_uz: 'Non', unit: 'pack', qty: '12.000' })] },
  'slow-movers': {
    range,
    items: [
      { product_id: 'p5', name_uz: 'Tuz', name_ru: 'Соль', unit: 'piece', on_hand: '30.000', sold_qty: '0.000', last_sold_at: null, days_since_last_sale: null },
      { product_id: 'p6', name_uz: 'Guruch', name_ru: 'Рис', unit: 'kg', on_hand: '40.000', sold_qty: '1.000', last_sold_at: '2026-11-01T19:30:00Z', days_since_last_sale: 16 }
    ]
  },
  'stock-valuation': {
    as_of: '2026-11-18',
    items: [{ product_id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', category_id: 'c1', category_name_uz: 'Sabzavotlar', category_name_ru: 'Овощи', on_hand: '86.500', last_cost: 5000, value: 432500 }],
    totals: { products: 1, value: 432500, products_without_cost: 2 }
  }
}

type Handler = (url: string) => Response | undefined

function stubApi(handler: Handler = () => undefined) {
  const fetchFn = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async (url) => {
    const handled = handler(url)
    if (handled) return handled
    const match = /^\/api\/admin\/reports\/([a-z-]+)\?/.exec(url)
    if (match?.[1] && reports[match[1]]) return json(reports[match[1]])
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const urls = (fetchFn: ReturnType<typeof stubApi>) => fetchFn.mock.calls.map(([url]) => url)

async function mountPage(locale = 'en') {
  setActivePinia(createPinia())
  const wrapper = mount(ReportsPage, {
    attachTo: document.body,
    global: {
      plugins: [createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

describe('report range presets in Tashkent', () => {
  it('uses the Tashkent day just before and after local midnight', () => {
    expect(storeToday(new Date('2026-11-30T18:59:00Z'))).toBe('2026-11-30')
    expect(storeToday(new Date('2026-11-30T19:00:00Z'))).toBe('2026-12-01')
  })

  it.each([
    ['today', '2026-11-30T18:59:00Z', { from: '2026-11-30', to: '2026-11-30' }],
    ['last7', '2026-11-30T18:59:00Z', { from: '2026-11-24', to: '2026-11-30' }],
    ['last30', '2026-11-30T18:59:00Z', { from: '2026-11-01', to: '2026-11-30' }],
    ['thisMonth', '2026-11-30T18:59:00Z', { from: '2026-11-01', to: '2026-11-30' }],
    ['today', '2026-11-30T19:00:00Z', { from: '2026-12-01', to: '2026-12-01' }],
    ['last7', '2026-11-30T19:00:00Z', { from: '2026-11-25', to: '2026-12-01' }],
    ['thisMonth', '2026-11-30T19:00:00Z', { from: '2026-12-01', to: '2026-12-01' }]
  ] as const)('%s at %s', (preset, now, expected) => {
    expect(presetRange(preset, new Date(now))).toEqual(expected)
  })

  it('rejects reversed, malformed and too long ranges', () => {
    expect(isRangeValid({ from: '2026-11-18', to: '2026-11-12' })).toBe(false)
    expect(isRangeValid({ from: '2026-02-30', to: '2026-03-01' })).toBe(false)
    expect(isRangeValid({ from: '', to: '2026-03-01' })).toBe(false)
    expect(isRangeValid({ from: '2025-01-01', to: '2026-01-01' })).toBe(true)
    expect(isRangeValid({ from: '2025-01-01', to: '2026-01-02' })).toBe(false)
  })

  it('clicking a preset requests the Tashkent dates', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-11-30T19:30:00Z'))
    const fetchFn = stubApi()
    const wrapper = await mountPage()
    await wrapper.get('[data-test="report-preset-thisMonth"]').trigger('click')
    await flushPromises()
    expect(urls(fetchFn).at(-1)).toBe('/api/admin/reports/sales-by-day?from=2026-12-01&to=2026-12-01')
    expect(wrapper.get('[data-test="report-preset-thisMonth"]').attributes('aria-pressed')).toBe('true')
    expect((wrapper.get('[data-test="report-from"]').element as HTMLInputElement).value).toBe('2026-12-01')
  })
})

describe('reports page', () => {
  it('renders sales by day with zero days, money, margin dash and the lines-without-cost hint', async () => {
    stubApi()
    const wrapper = await mountPage()
    const table = wrapper.get('[data-test="report-sales-by-day"]')
    expect(table.findAll('[data-test="report-row"]')).toHaveLength(2)
    expect(table.findAll('[data-test="cell-revenue"]')[1]?.text()).toBe('1 250 000 sum')
    expect(table.findAll('[data-test="cell-margin"]')[1]?.text()).toContain('—')
    expect(table.findAll('[data-test="cell-without-cost"]')[0]?.text()).toBe('Lines without cost: 2')
    expect(wrapper.get('[data-test="total-revenue"]').text()).toBe('1 250 000 sum')
    expect(wrapper.get('[data-test="total-without-cost"]').text()).toBe('Lines without cost: 2')
  })

  it('renders sales by category with Uncategorised and a total row', async () => {
    stubApi()
    const wrapper = await mountPage()
    await wrapper.get('[data-test="report-tab-sales-by-category"]').trigger('click')
    await flushPromises()
    const names = wrapper.findAll('[data-test="cell-name"]').map((cell) => cell.text())
    expect(names).toEqual(['Sabzavotlar', 'Uncategorised'])
    expect(wrapper.get('[data-test="report-total"]').text()).toContain('Total')
  })

  it('renders sales by product with A-99 quantities and loads more pages', async () => {
    const fetchFn = stubApi((url) =>
      url.includes('cursor=100') ? json({ range, items: [product({ product_id: 'p3', name_uz: 'Olma' })], totals, next_cursor: null }) : undefined
    )
    const wrapper = await mountPage()
    await wrapper.get('[data-test="report-tab-sales-by-product"]').trigger('click')
    await flushPromises()
    expect(urls(fetchFn).at(-1)).toBe('/api/admin/reports/sales-by-product?from=' + presetRange('last7').from + '&to=' + presetRange('last7').to + '&limit=100')
    const qty = wrapper.findAll('[data-test="cell-qty"]').map((cell) => cell.text())
    expect(qty).toEqual(['2,5 kg', '5'])
    await wrapper.get('[data-test="report-more"]').trigger('click')
    await flushPromises()
    expect(urls(fetchFn).at(-1)).toContain('cursor=100')
    expect(wrapper.findAll('[data-test="report-row"]')).toHaveLength(3)
    expect(wrapper.find('[data-test="report-more"]').exists()).toBe(false)
  })

  it('renders top sellers', async () => {
    stubApi()
    const wrapper = await mountPage()
    await wrapper.get('[data-test="report-tab-top-sellers"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="report-top-sellers"] [data-test="cell-name"]').text()).toBe('Non')
    expect(wrapper.get('[data-test="cell-qty"]').text()).toBe('12')
  })

  it('renders slow movers with never sold and days since last sale', async () => {
    stubApi()
    const wrapper = await mountPage()
    await wrapper.get('[data-test="report-tab-slow-movers"]').trigger('click')
    await flushPromises()
    const lastSold = wrapper.findAll('[data-test="cell-last-sold"]').map((cell) => cell.text())
    expect(lastSold).toEqual(['Never sold', '2026-11-02, 16 days ago'])
  })

  it('shows a stock-specific empty message for an empty stock valuation', async () => {
    stubApi((url) => (url.includes('stock-valuation') ? json({ as_of: '2026-11-18', items: [], totals: { products: 0, value: 0, products_without_cost: 0 } }) : undefined))
    const wrapper = await mountPage()
    await wrapper.get('[data-test="report-tab-stock-valuation"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="report-empty"]').text()).toContain('Nothing in stock.')
  })

  it('renders stock valuation without the date range', async () => {
    const fetchFn = stubApi()
    const wrapper = await mountPage()
    await wrapper.get('[data-test="report-tab-stock-valuation"]').trigger('click')
    await flushPromises()
    expect(urls(fetchFn).at(-1)).toBe('/api/admin/reports/stock-valuation?')
    expect(wrapper.find('[data-test="report-range"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="cell-value"]').text()).toBe('432 500 sum')
    expect(wrapper.get('[data-test="cell-qty"]').text()).toBe('86,5 kg')
    expect(wrapper.get('[data-test="total-without-cost"]').text()).toBe('Products without cost: 2')
  })

  it('shows the invalid range message and does not request the report', async () => {
    const fetchFn = stubApi()
    const wrapper = await mountPage()
    const before = fetchFn.mock.calls.length
    await wrapper.get('[data-test="report-from"]').setValue('2026-11-20')
    await wrapper.get('[data-test="report-to"]').setValue('2026-11-10')
    expect(wrapper.get('[data-test="report-range-invalid"]').text()).toContain('Check the dates')
    expect(wrapper.get('[data-test="report-apply"]').attributes('disabled')).toBeDefined()
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(fetchFn.mock.calls.length).toBe(before)
  })

  it('translates the backend report.range_invalid error', async () => {
    stubApi((url) => (url.includes('sales-by-day') ? fail('report.range_invalid', 422) : undefined))
    const wrapper = await mountPage('ru')
    expect(wrapper.get('[data-test="report-error"]').text()).toContain('Проверьте даты')
  })

  it('exports the csv with the admin locale and downloads it under the server filename', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const fetchFn = stubApi((url) =>
      url.includes('format=csv')
        ? new Response('﻿Date;Sales', { status: 200, headers: { 'Content-Type': 'text/csv', 'Content-Disposition': 'attachment; filename="yetkaz-sales-by-day-2026-11-12-2026-11-18.csv"' } })
        : undefined
    )
    const created = vi.fn(() => 'blob:report')
    const revoked = vi.fn()
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: created, revokeObjectURL: revoked }))
    const downloads: string[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      downloads.push(`${this.download}|${this.getAttribute('href') ?? ''}`)
    })
    const wrapper = await mountPage('uz')
    await wrapper.get('[data-test="report-export"]').trigger('click')
    await flushPromises()
    const call = fetchFn.mock.calls.find(([url]) => url.includes('format=csv'))
    expect(call?.[0]).toBe(`/api/admin/reports/sales-by-day?from=${presetRange('last7').from}&to=${presetRange('last7').to}&format=csv&lang=uz`)
    expect(call?.[1]?.credentials).toBe('same-origin')
    expect(downloads).toEqual(['yetkaz-sales-by-day-2026-11-12-2026-11-18.csv|blob:report'])
    expect(revoked).not.toHaveBeenCalled()
    vi.advanceTimersByTime(revokeDelayMs)
    expect(revoked).toHaveBeenCalledWith('blob:report')
    expect(wrapper.get('[data-test="report-export-done"]').text()).toBe('CSV fayl yuklab olindi.')
  })

  it('shows the export error and re-enables the button after a failed export', async () => {
    stubApi((url) => (url.includes('format=csv') ? fail('internal', 500) : undefined))
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click')
    const wrapper = await mountPage()
    await wrapper.get('[data-test="report-export"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="report-export-error"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="report-export"]').attributes('disabled')).toBeUndefined()
    expect(click).not.toHaveBeenCalled()
  })

  it('shows the load error with retry', async () => {
    stubApi((url) => (url.includes('sales-by-day') ? fail('internal', 500) : undefined))
    const wrapper = await mountPage()
    expect(wrapper.find('[data-test="report-error"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="report-sales-by-day"]').exists()).toBe(false)
  })
})

describe('csv download through the client', () => {
  it('refreshes the session once on 401 and reads the filename', async () => {
    const calls: string[] = []
    const fetchFn = vi.fn(async (url: string) => {
      calls.push(url)
      if (url === '/api/auth/refresh') return json({ id: 'u1' })
      if (calls.filter((item) => item === url).length === 1) return fail('auth.session_expired', 401)
      return new Response('a;b', { status: 200, headers: { 'Content-Disposition': 'attachment; filename="yetkaz-top-sellers-2026-11-01-2026-11-02.csv"' } })
    })
    const client = reportsApi(createApiClient(fetchFn))
    const file = await client.exportCsv('top-sellers', { from: '2026-11-01', to: '2026-11-02' }, 'ru')
    expect(file.filename).toBe('yetkaz-top-sellers-2026-11-01-2026-11-02.csv')
    expect(await file.blob.text()).toBe('a;b')
    expect(calls).toEqual([
      '/api/admin/reports/top-sellers?from=2026-11-01&to=2026-11-02&format=csv&lang=ru',
      '/api/auth/refresh',
      '/api/admin/reports/top-sellers?from=2026-11-01&to=2026-11-02&format=csv&lang=ru'
    ])
  })

  it('parses Content-Disposition variants', () => {
    expect(filenameFromDisposition('attachment; filename="a.csv"')).toBe('a.csv')
    expect(filenameFromDisposition("attachment; filename*=UTF-8''b%20c.csv")).toBe('b c.csv')
    expect(filenameFromDisposition(null)).toBeNull()
  })

  it('omits the range for stock valuation exports', () => {
    expect(reportCsvPath('stock-valuation', range, 'en')).toBe('/admin/reports/stock-valuation?format=csv&lang=en')
  })

  it('shows Reports in the admin menu for owner and admin only', () => {
    expect(visibleNav(['admin']).map((item) => item.to)).toContain('/admin/reports')
    expect(visibleNav(['picker', 'cashier']).map((item) => item.to)).not.toContain('/admin/reports')
  })
})
