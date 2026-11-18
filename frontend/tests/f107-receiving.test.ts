// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import SuppliersPage from '../src/ui/admin/receiving/SuppliersPage.vue'
import ReceiptsPage from '../src/ui/admin/receiving/ReceiptsPage.vue'
import ReceiptPage from '../src/ui/admin/receiving/ReceiptPage.vue'
import { messages } from '../src/core/i18n'
import { addQty } from '../src/core/stores/receiving'
import { hasMessage } from '../src/core/i18n/keys'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const product = {
  id: 'p1', category_id: null, name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg', step: '0.500', is_weighed: true, price: 12000,
  last_cost: 9000, shelf_location: null, track_expiry: true, low_stock_threshold: null, active: true, search_text: 'olma',
  photo: null, photos: [], aliases: [], barcodes: ['0042']
}
const base = {
  id: 'r1', number: 7, status: 'draft', supplier_id: null, note: null, posted_at: null, posted_by: null, reverses_id: null,
  reversed_by_id: null, created_by: null, created_at: '2026-11-18T08:00:00Z', total: 0, line_count: 0, lines: [] as unknown[]
}
const line = { id: 'l1', product_id: 'p1', qty: '0.500', unit_cost: 9000, expiry_date: null, total: 4500 }

type Handler = (url: string, init?: RequestInit) => Response | undefined

function stubApi(handler: Handler) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = handler(url, init)
    if (handled) return handled
    if (url.startsWith('/api/admin/suppliers')) return json({ items: [{ id: 's1', name: 'Ali Savdo', phone: null, note: null, active: true }] })
    if (url === '/api/admin/products/p1') return json(product)
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function callsTo(fetchFn: ReturnType<typeof stubApi>, method: string, path: string) {
  return fetchFn.mock.calls.filter(([url, init]) => url === path && (init?.method ?? 'GET') === method)
}

async function mountPage(component: unknown, path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/scan', name: 'admin-scan', component: empty },
      { path: '/admin/suppliers', name: 'admin-suppliers', component: empty },
      { path: '/admin/receipts', name: 'admin-receipts', component: empty },
      { path: '/admin/receipts/:id', name: 'admin-receipt', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof SuppliersPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return { wrapper, router }
}

async function scan(wrapper: Awaited<ReturnType<typeof mountPage>>['wrapper'], code: string) {
  await wrapper.find('[data-test="scanner-manual"]').setValue(code)
  await wrapper.find('[data-test="scanner-manual"]').trigger('keydown', { key: 'Enter' })
  await flushPromises()
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('receiving helpers and catalogues', () => {
  it('adds the product step without float drift', () => {
    expect(addQty('0.500', '0.500')).toBe('1')
    expect(addQty('0.1', '0.2')).toBe('0.3')
  })

  it('translates every backend receiving error code in uz ru en', () => {
    const codes = ['supplier.not_found', 'supplier.name_invalid', 'supplier.name_taken', 'receipt.not_found', 'receipt.line_not_found', 'receipt.not_draft', 'receipt.empty', 'receipt.not_reversible', 'receipt.qty_invalid', 'receipt.cost_invalid', 'receipt.reason_invalid', 'receipt.too_many_lines', 'receipt.invalid_cursor', 'receipt.invalid_date_range', 'inventory.product_not_found', 'inventory.negative_not_allowed', 'supplier.inactive', 'supplier.field_invalid', 'receipt.field_invalid', 'receipt.product_inactive']
    for (const locale of ['uz', 'ru', 'en'] as const) for (const code of codes) expect(hasMessage(messages[locale], `errors.${code}`), `${locale} ${code}`).toBe(true)
  })
})

describe('suppliers page', () => {
  it('adds a supplier through the inline panel and lists it', async () => {
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/suppliers' && init?.method === 'POST') return json({ id: 's2', name: 'Zara Foods', phone: '+998901112233', note: null, active: true }, 201)
      return undefined
    })
    const { wrapper } = await mountPage(SuppliersPage, '/admin/suppliers')
    await wrapper.find('[data-test="supplier-add"]').trigger('click')
    await wrapper.find('[data-test="supplier-name"]').setValue('Zara Foods')
    await wrapper.find('[data-test="supplier-phone"]').setValue('+998901112233')
    await wrapper.find('[data-test="supplier-panel"]').trigger('submit')
    await flushPromises()
    expect(JSON.parse(String(callsTo(fetchFn, 'POST', '/api/admin/suppliers')[0]?.[1]?.body))).toEqual({ name: 'Zara Foods', phone: '+998901112233', note: null })
    expect(wrapper.findAll('[data-test="supplier-row"]').map((row) => row.text())).toEqual([expect.stringContaining('Zara Foods'), expect.stringContaining('Ali Savdo')])
    expect(wrapper.find('[data-test="supplier-saved"]').exists()).toBe(true)
  })

  it('edits a supplier and shows a translated name_taken error keeping the panel open', async () => {
    stubApi((url, init) => (url === '/api/admin/suppliers/s1' && init?.method === 'PATCH' ? fail('supplier.name_taken', 409) : undefined))
    const { wrapper } = await mountPage(SuppliersPage, '/admin/suppliers')
    await wrapper.find('[data-test="supplier-edit"]').trigger('click')
    expect((wrapper.find('[data-test="supplier-name"]').element as HTMLInputElement).value).toBe('Ali Savdo')
    await wrapper.find('[data-test="supplier-name"]').setValue('Sam')
    await wrapper.find('[data-test="supplier-panel"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="supplier-error"]').text()).toContain('A supplier with this name already exists.')
    expect(wrapper.find('[data-test="supplier-panel"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="supplier-row"]').text()).toContain('Ali Savdo')
  })

  it('deactivates a supplier and shows the inactive pill', async () => {
    stubApi((url, init) => (url === '/api/admin/suppliers/s1' && init?.method === 'PATCH' ? json({ id: 's1', name: 'Ali Savdo', phone: null, note: null, active: false }) : undefined))
    const { wrapper } = await mountPage(SuppliersPage, '/admin/suppliers')
    await wrapper.find('[data-test="supplier-toggle"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="supplier-row"]').text()).toContain('Inactive')
  })
})

describe('receipts list', () => {
  it('lists receipts and refetches with status and supplier filters', async () => {
    const fetchFn = stubApi((url) =>
      url.startsWith('/api/admin/receipts?') ? json({ items: [{ ...base, status: 'posted', supplier_id: 's1', total: 45000, line_count: 2 }], next_cursor: null }) : undefined
    )
    const { wrapper } = await mountPage(ReceiptsPage, '/admin/receipts')
    const row = wrapper.find('[data-test="receipt-row"]')
    expect(row.text()).toContain('No. 7')
    expect(row.text()).toContain('Ali Savdo')
    expect(row.text()).toContain('Posted')
    expect(row.text()).toContain('2 lines')
    expect(row.text()).toMatch(/45\s000/)
    await wrapper.find('[data-test="receipts-status"]').setValue('draft')
    await flushPromises()
    await wrapper.find('[data-test="receipts-supplier"]').setValue('s1')
    await flushPromises()
    const urls = fetchFn.mock.calls.map(([url]) => url).filter((url) => url.startsWith('/api/admin/receipts?'))
    expect(urls.at(-1)).toBe('/api/admin/receipts?status=draft&supplier_id=s1&limit=50')
  })

  it('shows the error state when the list fails', async () => {
    stubApi(() => undefined)
    const { wrapper } = await mountPage(ReceiptsPage, '/admin/receipts')
    expect(wrapper.find('[data-test="receipts-error"]').exists()).toBe(true)
  })

  it('creates a draft and opens it', async () => {
    stubApi((url, init) => {
      if (url === '/api/admin/receipts' && init?.method === 'POST') return json({ ...base, id: 'r9' }, 201)
      if (url.startsWith('/api/admin/receipts?')) return json({ items: [], next_cursor: null })
      return undefined
    })
    const { wrapper, router } = await mountPage(ReceiptsPage, '/admin/receipts')
    expect(wrapper.find('[data-test="receipts-empty"]').exists()).toBe(true)
    await wrapper.find('[data-test="receipt-new"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/receipts/r9')
  })
})

describe('receipt editor', () => {
  it('adds a scanned product as a line with qty = step and cost prefilled from last_cost', async () => {
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json(base)
      if (url === '/api/staff/barcodes/0042') return json({ product })
      if (url === '/api/admin/receipts/r1/lines' && init?.method === 'POST') return json({ ...base, total: 4500, lines: [line] }, 201)
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    expect(wrapper.find('[data-test="receipt-no-lines"]').exists()).toBe(true)
    await scan(wrapper, '0042')
    expect(JSON.parse(String(callsTo(fetchFn, 'POST', '/api/admin/receipts/r1/lines')[0]?.[1]?.body))).toEqual({ product_id: 'p1', qty: '0.500', unit_cost: 9000, expiry_date: null })
    expect(wrapper.find('[data-test="receipt-line-name"]').text()).toBe('Olma')
    expect((wrapper.find('[data-test="receipt-line-cost"]').element as HTMLInputElement).value).toBe('9000')
    expect(wrapper.find('[data-test="receipt-line-expiry-tracked"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="receipt-total"]').text()).toMatch(/4\s500/)
  })

  it('increments the qty by the product step when the scanned product is already on the draft', async () => {
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json({ ...base, lines: [line] })
      if (url === '/api/staff/barcodes/0042') return json({ product })
      if (url === '/api/admin/receipts/r1/lines/l1' && init?.method === 'PATCH') return json({ ...base, total: 9000, lines: [{ ...line, qty: '1.000', total: 9000 }] })
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    await scan(wrapper, '0042')
    expect(JSON.parse(String(callsTo(fetchFn, 'PATCH', '/api/admin/receipts/r1/lines/l1')[0]?.[1]?.body))).toEqual({ qty: '1' })
    expect(callsTo(fetchFn, 'POST', '/api/admin/receipts/r1/lines')).toHaveLength(0)
    expect(wrapper.findAll('[data-test="receipt-line"]')).toHaveLength(1)
    expect((wrapper.find('[data-test="receipt-line-qty"]').element as HTMLInputElement).value).toBe('1.000')
    expect((wrapper.find('[data-test="receipt-line-qty"]').element as HTMLInputElement).step).toBe('0.500')
  })

  it('shows a translated message with a scanner link for an unknown code', async () => {
    stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json(base)
      if (url === '/api/staff/barcodes/999') return fail('barcode.not_found', 404)
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    await scan(wrapper, '999')
    expect(wrapper.find('[data-test="receipt-unknown"]').text()).toContain('No product has code 999.')
    expect(wrapper.find('[data-test="receipt-unknown-link"]').attributes('href')).toBe('/admin/scan')
  })

  it('adds a line from product search', async () => {
    vi.useFakeTimers()
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json(base)
      if (url.startsWith('/api/admin/products?')) return json({ items: [product], total: 1, limit: 20, offset: 0 })
      if (url === '/api/admin/receipts/r1/lines' && init?.method === 'POST') return json({ ...base, total: 4500, lines: [line] }, 201)
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    await wrapper.find('[data-test="receipt-search"]').setValue('olma')
    await vi.advanceTimersByTimeAsync(400)
    await flushPromises()
    await wrapper.find('[data-test="receipt-search-add"]').trigger('click')
    await flushPromises()
    expect(callsTo(fetchFn, 'POST', '/api/admin/receipts/r1/lines')).toHaveLength(1)
    expect(wrapper.find('[data-test="receipt-line-name"]').text()).toBe('Olma')
  })

  it('posts only after the confirm tap and becomes read-only', async () => {
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json({ ...base, total: 4500, lines: [line] })
      if (url === '/api/admin/receipts/r1/post' && init?.method === 'POST') return json({ ...base, status: 'posted', total: 4500, lines: [line] })
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    await wrapper.find('[data-test="receipt-post"]').trigger('click')
    await flushPromises()
    expect(callsTo(fetchFn, 'POST', '/api/admin/receipts/r1/post')).toHaveLength(0)
    expect(wrapper.find('[data-test="receipt-post-confirm"]').text()).toContain('Post receipt No. 7?')
    await wrapper.find('[data-test="receipt-post-yes"]').trigger('click')
    await flushPromises()
    expect(callsTo(fetchFn, 'POST', '/api/admin/receipts/r1/post')).toHaveLength(1)
    expect(wrapper.find('[data-test="receipt-posted"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="receipt-readonly"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="receipt-add"]').exists()).toBe(false)
    expect((wrapper.find('[data-test="receipt-line-qty"]').element as HTMLInputElement).disabled).toBe(true)
    expect(wrapper.find('[data-test="receipt-line-remove"]').exists()).toBe(false)
  })

  it('keeps the draft editable and shows the translated error when posting fails', async () => {
    stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json({ ...base, lines: [line] })
      if (url === '/api/admin/receipts/r1/post') return fail('receipt.not_draft', 409)
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    await wrapper.find('[data-test="receipt-post"]').trigger('click')
    await wrapper.find('[data-test="receipt-post-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="receipt-error"]').text()).toContain('This receipt is posted and cannot be changed.')
    expect(wrapper.find('[data-test="receipt-posted"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="receipt-post"]').exists()).toBe(true)
  })

  it('requires a reason to reverse and opens the counter-document', async () => {
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json({ ...base, status: 'posted', lines: [line] })
      if (url === '/api/admin/receipts/r1/reverse') return json({ ...base, id: 'r2', number: 8, status: 'posted', reverses_id: 'r1', lines: [line] }, 201)
      return undefined
    })
    const { wrapper, router } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    await wrapper.find('[data-test="receipt-reverse"]').trigger('click')
    expect(wrapper.find('[data-test="receipt-reverse-yes"]').attributes('disabled')).toBeDefined()
    await wrapper.find('[data-test="receipt-reverse-form"]').trigger('submit')
    await flushPromises()
    expect(callsTo(fetchFn, 'POST', '/api/admin/receipts/r1/reverse')).toHaveLength(0)
    await wrapper.find('[data-test="receipt-reverse-reason"]').setValue('Wrong supplier')
    await wrapper.find('[data-test="receipt-reverse-form"]').trigger('submit')
    await flushPromises()
    expect(JSON.parse(String(callsTo(fetchFn, 'POST', '/api/admin/receipts/r1/reverse')[0]?.[1]?.body))).toEqual({ reason: 'Wrong supplier' })
    expect(router.currentRoute.value.fullPath).toBe('/admin/receipts/r2')
  })

  it('shows links between a reversed receipt and its counter-document, without reverse on either', async () => {
    stubApi((url, init) => (url === '/api/admin/receipts/r1' && !init?.method ? json({ ...base, status: 'reversed', reversed_by_id: 'r2', lines: [line] }) : undefined))
    const { wrapper, router } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    expect(wrapper.find('[data-test="receipt-status"]').text()).toContain('Reversed')
    expect(wrapper.find('[data-test="receipt-reverse"]').exists()).toBe(false)
    await wrapper.find('[data-test="receipt-open-counter"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/receipts/r2')
  })
})

describe('F-107 review fixes', () => {
  it('queues back-to-back scans so increments stack and an unknown code in the middle keeps its message', async () => {
    let qty = '0.500'
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json({ ...base, lines: [line] })
      if (url === '/api/staff/barcodes/0042') return json({ product })
      if (url === '/api/staff/barcodes/999') return fail('barcode.not_found', 404)
      if (url === '/api/admin/receipts/r1/lines/l1' && init?.method === 'PATCH') {
        qty = String(JSON.parse(String(init.body)).qty)
        return json({ ...base, lines: [{ ...line, qty }] })
      }
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    const input = wrapper.find('[data-test="scanner-manual"]')
    for (const code of ['0042', '999', '0042']) {
      await input.setValue(code)
      await input.trigger('keydown', { key: 'Enter' })
    }
    await flushPromises()
    await flushPromises()
    const bodies = callsTo(fetchFn, 'PATCH', '/api/admin/receipts/r1/lines/l1').map(([, init]) => JSON.parse(String(init?.body)))
    expect(bodies).toEqual([{ qty: '1' }, { qty: '1.5' }])
    expect((wrapper.find('[data-test="receipt-line-qty"]').element as HTMLInputElement).value).toBe('1.5')
    expect(wrapper.find('[data-test="receipt-unknown"]').text()).toContain('No product has code 999.')
  })

  it.each([['', false], ['12.5', true], ['-3', true]])('ignores unit cost %j without a request and restores the input', async (text, hint) => {
    const fetchFn = stubApi((url, init) => (url === '/api/admin/receipts/r1' && !init?.method ? json({ ...base, lines: [line] }) : undefined))
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    const cost = wrapper.find('[data-test="receipt-line-cost"]')
    await cost.setValue(text)
    await flushPromises()
    expect(callsTo(fetchFn, 'PATCH', '/api/admin/receipts/r1/lines/l1')).toHaveLength(0)
    expect((cost.element as HTMLInputElement).value).toBe('9000')
    expect(wrapper.find('[data-test="receipt-line-cost-hint"]').exists()).toBe(hint)
    if (hint) expect(wrapper.find('[data-test="receipt-line-cost-hint"]').text()).toContain('Enter a whole so‘m amount')
  })

  it('sends a whole unit cost as an integer', async () => {
    const fetchFn = stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json({ ...base, lines: [line] })
      if (url === '/api/admin/receipts/r1/lines/l1' && init?.method === 'PATCH') return json({ ...base, lines: [{ ...line, unit_cost: 9500 }] })
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    await wrapper.find('[data-test="receipt-line-cost"]').setValue('9500')
    await wrapper.find('[data-test="receipt-line-cost"]').trigger('change')
    await flushPromises()
    expect(JSON.parse(String(callsTo(fetchFn, 'PATCH', '/api/admin/receipts/r1/lines/l1')[0]?.[1]?.body))).toEqual({ unit_cost: 9500 })
  })

  it('hides inactive suppliers in the editor except the one already on the draft', async () => {
    stubApi((url, init) => {
      if (url === '/api/admin/receipts/r1' && !init?.method) return json({ ...base, supplier_id: 's2' })
      if (url.startsWith('/api/admin/suppliers')) {
        return json({ items: [
          { id: 's1', name: 'Ali Savdo', phone: null, note: null, active: true },
          { id: 's2', name: 'Zara Trade', phone: null, note: null, active: false },
          { id: 's3', name: 'Sam Market', phone: null, note: null, active: false }
        ] })
      }
      return undefined
    })
    const { wrapper } = await mountPage(ReceiptPage, '/admin/receipts/r1')
    const names = wrapper.findAll('[data-test="receipt-supplier"] option').map((option) => option.text())
    expect(names).toEqual(['No supplier', 'Ali Savdo', 'Zara Trade'])
  })

  it('shows line count and marks a counter-document total as a negative reversal', async () => {
    stubApi((url) =>
      url.startsWith('/api/admin/receipts?')
        ? json({ items: [{ ...base, id: 'r2', number: 8, status: 'posted', reverses_id: 'r1', total: 45000, line_count: 3 }], next_cursor: null })
        : undefined
    )
    const { wrapper } = await mountPage(ReceiptsPage, '/admin/receipts')
    expect(wrapper.find('[data-test="receipt-line-count"]').text()).toBe('3 lines')
    expect(wrapper.find('[data-test="receipt-reversal"]').text()).toBe('Reversal')
    expect(wrapper.find('[data-test="receipt-row-total"]').text()).toMatch(/^-45\s000/)
  })
})
