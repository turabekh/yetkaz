// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { Quasar } from 'quasar'
import StocktakesPage from '../src/ui/admin/stocktake/StocktakesPage.vue'
import StocktakePage from '../src/ui/admin/stocktake/StocktakePage.vue'
import { messages } from '../src/core/i18n'
import { hasMessage } from '../src/core/i18n/keys'
import { countProblem, countRule, parseCounted } from '../src/core/domain/stocktake'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}
const fail = (code: string, status: number) => json({ code, message: code, fields: null }, status)

const stocktake = {
  id: 's1', number: 3, scope: 'all', category_id: null, category_name: null as string | null, status: 'counting', note: null,
  started_at: '2026-11-18T08:00:00Z', started_by: null, posted_at: null, posted_by: null
}
const cola = {
  product_id: 'p1', name_uz: 'Kola', name_ru: 'Кола', unit: 'piece', step: '1.000', is_weighed: false, last_cost: 5000 as number | null, expected: '10.000', on_hand: '9.000',
  since_start: '-1.000', counted: null as string | null, counted_at: null, difference: null as string | null, value_impact: null as number | null
}
const olma = {
  product_id: 'p2', name_uz: 'Olma', name_ru: 'Яблоко', unit: 'kg', step: '0.001', is_weighed: true, last_cost: 9000, expected: '5.000', on_hand: '5.000',
  since_start: '0.000', counted: null as string | null, counted_at: null, difference: null as string | null, value_impact: null as number | null
}
const summary = { total_lines: 2, counted_lines: 0, uncounted_lines: 2, changed_lines: 0, value_up: 0, value_down: 0, value_net: 0, lines_without_cost: 0 }
const review = (over: Partial<typeof stocktake> = {}, lines = [cola, olma]) => ({ stocktake: { ...stocktake, ...over }, lines, summary })
const barcode = (id: string, weighed: boolean) => ({
  product: { id, name_uz: 'x', name_ru: 'x', unit: weighed ? 'kg' : 'piece', step: weighed ? '0.100' : '1.000', is_weighed: weighed, price: 1, active: true, barcodes: [] }
})

type Handler = (url: string, init?: RequestInit) => Response | Promise<Response | undefined> | undefined

function stubApi(handler: Handler) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    const handled = await handler(url, init)
    if (handled) return handled
    if (url === '/api/admin/categories') return json({ items: [{ id: 'c1', parent_id: null, name_uz: 'Ichimliklar', name_ru: 'Напитки', sort: 0, product_count: 2 }] })
    if (url.startsWith('/api/admin/stocktakes?')) return json({ items: [{ ...stocktake, counted_lines: 1, total_lines: 2 }], next_cursor: null })
    if (url === '/api/admin/stocktakes/s1') return json(review())
    if (url === '/api/staff/barcodes/111') return json(barcode('p1', false))
    if (url === '/api/staff/barcodes/222') return json(barcode('p2', true))
    if (url === '/api/staff/barcodes/999') return json(barcode('p9', false))
    return fail('internal', 500)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const calls = (fetchFn: ReturnType<typeof stubApi>, method: string, path: string) =>
  fetchFn.mock.calls.filter(([url, init]) => url === path && (init?.method ?? 'GET') === method)
const bodyOf = (call: unknown[]) => JSON.parse(String((call[1] as RequestInit).body)) as unknown

async function mountPage(component: unknown, path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const empty = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/stocktakes', name: 'admin-stocktakes', component: empty },
      { path: '/admin/stocktakes/:id', name: 'admin-stocktake', component: empty }
    ]
  })
  await router.push(path)
  const wrapper = mount(component as typeof StocktakesPage, {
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
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('stocktake list and start', () => {
  it('lists stocktakes with number, scope and status', async () => {
    stubApi(() => undefined)
    const { wrapper } = await mountPage(StocktakesPage, '/admin/stocktakes')
    const row = wrapper.find('[data-test="stocktake-row"]')
    expect(row.find('[data-test="stocktake-number"]').text()).toBe('No. 3')
    expect(row.find('[data-test="stocktake-scope"]').text()).toBe('All products')
    expect(row.text()).toContain('Counting')
  })

  it('starts a count for all products and opens it', async () => {
    const fetchFn = stubApi((url, init) => (url === '/api/admin/stocktakes' && init?.method === 'POST' ? json(review(), 201) : undefined))
    const { wrapper, router } = await mountPage(StocktakesPage, '/admin/stocktakes')
    await wrapper.find('[data-test="stocktake-start"]').trigger('click')
    await flushPromises()
    expect(bodyOf(calls(fetchFn, 'POST', '/api/admin/stocktakes')[0]!)).toEqual({ scope: 'all' })
    expect(router.currentRoute.value.fullPath).toBe('/admin/stocktakes/s1')
  })

  it('starts a count for a chosen category', async () => {
    const fetchFn = stubApi((url, init) => (url === '/api/admin/stocktakes' && init?.method === 'POST' ? json(review(), 201) : undefined))
    const { wrapper } = await mountPage(StocktakesPage, '/admin/stocktakes')
    await wrapper.find('[data-test="stocktake-scope-category"]').setValue(true)
    expect(wrapper.find('[data-test="stocktake-start"]').attributes('disabled')).toBeDefined()
    await wrapper.find('[data-test="stocktake-category"]').setValue('c1')
    await wrapper.find('[data-test="stocktake-start"]').trigger('click')
    await flushPromises()
    expect(bodyOf(calls(fetchFn, 'POST', '/api/admin/stocktakes')[0]!)).toEqual({ scope: 'category', category_id: 'c1' })
  })

  it('shows the translated already-open error and stays on the list', async () => {
    stubApi((url, init) => (url === '/api/admin/stocktakes' && init?.method === 'POST' ? fail('stocktake.already_open', 409) : undefined))
    const { wrapper, router } = await mountPage(StocktakesPage, '/admin/stocktakes')
    await wrapper.find('[data-test="stocktake-start"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="stocktake-start-error"]').text()).toBe(messages.en.errors.stocktake.already_open)
    expect(router.currentRoute.value.fullPath).toBe('/admin/stocktakes')
  })

  it('shows the error state when the list fails', async () => {
    stubApi((url) => (url.startsWith('/api/admin/stocktakes?') ? fail('internal', 500) : undefined))
    const { wrapper } = await mountPage(StocktakesPage, '/admin/stocktakes')
    expect(wrapper.find('[data-test="stocktakes-error"]').exists()).toBe(true)
  })
})

describe('counting', () => {
  it('adds one step when a piece product is scanned', async () => {
    const fetchFn = stubApi((url) => (url === '/api/admin/stocktakes/s1/lines/p1/add' ? json({ ...cola, counted: '1.000' }) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await scan(wrapper, '111')
    await flushPromises()
    expect(bodyOf(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/lines/p1/add')[0]!)).toEqual({ delta: '1.000' })
    expect(wrapper.find('[data-test="count-progress"]').text()).toBe('1 of 2 counted')
  })

  it('asks for the weight when a weighed product is scanned and adds it', async () => {
    const fetchFn = stubApi((url) => (url === '/api/admin/stocktakes/s1/lines/p2/add' ? json({ ...olma, counted: '1.25' }) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await scan(wrapper, '222')
    await flushPromises()
    expect(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/lines/p2/add')).toHaveLength(0)
    expect(wrapper.find('[data-test="count-weigh"]').text()).toContain('Weigh Olma')
    await wrapper.find('[data-test="count-weigh-input"]').setValue('1,25')
    await wrapper.find('[data-test="count-weigh-add"]').trigger('click')
    await flushPromises()
    expect(bodyOf(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/lines/p2/add')[0]!)).toEqual({ delta: '1.25' })
    expect(wrapper.find('[data-test="count-weigh"]').exists()).toBe(false)
  })

  it('processes rapid scans in order', async () => {
    let release: () => void = () => undefined
    const gate = new Promise<void>((resolve) => { release = resolve })
    const order: string[] = []
    stubApi(async (url) => {
      if (url.startsWith('/api/staff/barcodes/')) order.push(url)
      if (url === '/api/staff/barcodes/111' && order.length === 1) {
        await gate
        return json(barcode('p1', false))
      }
      if (url === '/api/admin/stocktakes/s1/lines/p1/add') return json({ ...cola, counted: '1.000' })
      return undefined
    })
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await scan(wrapper, '111')
    await scan(wrapper, '222')
    await flushPromises()
    expect(order).toEqual(['/api/staff/barcodes/111'])
    release()
    await flushPromises()
    expect(order).toEqual(['/api/staff/barcodes/111', '/api/staff/barcodes/222'])
    expect(wrapper.find('[data-test="count-weigh"]').exists()).toBe(true)
  })

  it('shows a translated message when the scanned product is out of scope', async () => {
    const fetchFn = stubApi(() => undefined)
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await scan(wrapper, '999')
    await flushPromises()
    expect(wrapper.find('[data-test="count-error"]').text()).toBe(messages.en.errors.stocktake.product_out_of_scope)
    expect(fetchFn.mock.calls.some(([url]) => String(url).includes('/add'))).toBe(false)
  })

  it('sets the counted quantity and resets the input after a failed save', async () => {
    let ok = true
    const fetchFn = stubApi((url) => {
      if (url !== '/api/admin/stocktakes/s1/lines/p1') return undefined
      return ok ? json({ ...cola, counted: '7.000', difference: '-2.000', value_impact: -10000 }) : fail('stocktake.not_counting', 409)
    })
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.find('[data-test="count-filter-all"]').trigger('click')
    const input = () => wrapper.findAll('[data-test="count-line-input"]')[0]!
    await input().setValue('7')
    await flushPromises()
    expect(bodyOf(calls(fetchFn, 'PUT', '/api/admin/stocktakes/s1/lines/p1')[0]!)).toEqual({ counted: '7' })
    expect(wrapper.findAll('[data-test="count-line-state"]')[0]!.text()).toBe('Counted')
    ok = false
    await input().setValue('8')
    await flushPromises()
    expect(wrapper.find('[data-test="count-error"]').text()).toBe(messages.en.errors.stocktake.not_counting)
    expect((input().element as HTMLInputElement).value).toBe('7.000')
  })

  it('rejects invalid quantities without calling the API', async () => {
    const fetchFn = stubApi(() => undefined)
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.findAll('[data-test="count-line-input"]')[0]!.setValue('1.2345')
    await flushPromises()
    expect(calls(fetchFn, 'PUT', '/api/admin/stocktakes/s1/lines/p1')).toHaveLength(0)
    expect(wrapper.find('[data-test="count-error"]').text()).toBe(messages.en.errors.stocktake.qty_invalid)
    expect(parseCounted('-1')).toBeNull()
    expect(parseCounted('0')).toBe('0')
  })

  it('search jumps to a line and the filter hides counted lines', async () => {
    stubApi((url) => (url === '/api/admin/stocktakes/s1' ? json(review({}, [{ ...cola, counted: '10.000', difference: '1.000', value_impact: 5000 }, olma])) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    expect(wrapper.findAll('[data-test="count-line-name"]').map((n) => n.text())).toEqual(['Olma'])
    await wrapper.find('[data-test="count-filter-difference"]').trigger('click')
    expect(wrapper.findAll('[data-test="count-line-name"]').map((n) => n.text())).toEqual(['Kola'])
    await wrapper.find('[data-test="count-filter-all"]').trigger('click')
    await wrapper.find('[data-test="count-search"]').setValue('olm')
    expect(wrapper.findAll('[data-test="count-line-name"]').map((n) => n.text())).toEqual(['Olma'])
  })
})

describe('review, post and cancel', () => {
  const counted = [{ ...cola, counted: '7.000', difference: '-2.000', value_impact: -10000 }, olma]

  it('shows expected, movements, counted, difference, value and totals with the uncounted note', async () => {
    stubApi((url) => (url === '/api/admin/stocktakes/s1' ? json(review({}, counted)) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.find('[data-test="count-tab-review"]').trigger('click')
    const line = wrapper.findAll('[data-test="review-line"]')[0]!
    expect(line.find('[data-test="review-expected"]').text()).toBe('10 pcs')
    expect(line.find('[data-test="review-since"]').text()).toBe('-1 pcs')
    expect(line.find('[data-test="review-counted"]').text()).toBe('7 pcs')
    expect(line.find('[data-test="review-difference"]').text()).toBe('-2 pcs')
    expect(line.find('[data-test="review-value"]').text()).toContain('10')
    expect(wrapper.find('[data-test="review-total-down"]').text()).toContain('10')
    expect(wrapper.find('[data-test="review-uncounted"]').text()).toContain('1 products are not counted')
  })

  it('posts after the inline confirm and becomes read-only', async () => {
    const fetchFn = stubApi((url) => {
      if (url === '/api/admin/stocktakes/s1') return json(review({}, counted))
      if (url === '/api/admin/stocktakes/s1/post') return json(review({ status: 'posted' }, counted))
      return undefined
    })
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.find('[data-test="count-post"]').trigger('click')
    expect(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/post')).toHaveLength(0)
    await wrapper.find('[data-test="count-post-yes"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/post')).toHaveLength(1)
    expect(wrapper.find('[data-test="count-posted"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="count-readonly"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="count-post"]').exists()).toBe(false)
  })

  it('keeps counting state when posting fails', async () => {
    stubApi((url) => {
      if (url === '/api/admin/stocktakes/s1') return json(review({}, counted))
      if (url === '/api/admin/stocktakes/s1/post') return fail('stocktake.not_counting', 409)
      return undefined
    })
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.find('[data-test="count-post"]').trigger('click')
    await wrapper.find('[data-test="count-post-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="count-error"]').text()).toBe(messages.en.errors.stocktake.not_counting)
    expect(wrapper.find('[data-test="count-posted"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="count-post"]').exists()).toBe(true)
  })

  it('cancels after confirm', async () => {
    const fetchFn = stubApi((url) => (url === '/api/admin/stocktakes/s1/cancel' ? json({ ...stocktake, status: 'cancelled' }) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.find('[data-test="count-cancel"]').trigger('click')
    await wrapper.find('[data-test="count-cancel-yes"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/cancel')).toHaveLength(1)
    expect(wrapper.find('[data-test="count-cancelled"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('Cancelled')
  })

  it('a posted stocktake is read-only: no scanner, disabled inputs, no actions', async () => {
    stubApi((url) => (url === '/api/admin/stocktakes/s1' ? json(review({ status: 'posted' })) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    expect(wrapper.find('[data-test="count-readonly"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="count-scan"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="count-post"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="count-cancel"]').exists()).toBe(false)
    expect(wrapper.findAll('[data-test="count-line-input"]')[0]!.attributes('disabled')).toBeDefined()
  })
})

describe('stocktake i18n', () => {
  it('translates every stocktake error code in uz, ru and en', () => {
    const codes = ['not_found', 'category_not_found', 'already_open', 'not_counting', 'product_out_of_scope', 'empty_scope', 'qty_invalid', 'scope_invalid', 'invalid_cursor']
    for (const locale of ['uz', 'ru', 'en'] as const) for (const code of codes) expect(hasMessage(messages[locale], `errors.stocktake.${code}`)).toBe(true)
  })
})

describe('stocktake follow-ups', () => {
  const nok = {
    ...olma, product_id: 'p3', name_uz: 'Nok', name_ru: 'Груша'
  }
  const listItem = (id: string, number: number, over: Record<string, unknown> = {}) => ({ ...stocktake, id, number, counted_lines: 0, total_lines: 0, ...over })

  it('list rows show counted of total and the category name, and load more appends the next page', async () => {
    const fetchFn = stubApi((url) => {
      if (url === '/api/admin/stocktakes?limit=50') {
        return json({ items: [listItem('s1', 3, { scope: 'category', category_id: null, category_name: 'Mevalar', counted_lines: 4, total_lines: 9 })], next_cursor: '3' })
      }
      if (url === '/api/admin/stocktakes?limit=50&cursor=3') return json({ items: [listItem('s0', 2, { status: 'posted', counted_lines: 5, total_lines: 5 })], next_cursor: null })
      return undefined
    })
    const { wrapper } = await mountPage(StocktakesPage, '/admin/stocktakes')
    const row = wrapper.find('[data-test="stocktake-row"]')
    expect(row.find('[data-test="stocktake-progress"]').text()).toBe('4 of 9 counted')
    expect(row.find('[data-test="stocktake-scope"]').text()).toBe('Category: Mevalar')
    await wrapper.find('[data-test="stocktakes-more"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'GET', '/api/admin/stocktakes?limit=50&cursor=3')).toHaveLength(1)
    expect(wrapper.findAll('[data-test="stocktake-number"]').map((n) => n.text())).toEqual(['No. 3', 'No. 2'])
    expect(wrapper.find('[data-test="stocktakes-more"]').exists()).toBe(false)
  })

  it('a failed load more keeps the rows and the button and shows an error', async () => {
    stubApi((url) => {
      if (url === '/api/admin/stocktakes?limit=50') return json({ items: [listItem('s1', 3)], next_cursor: '3' })
      if (url === '/api/admin/stocktakes?limit=50&cursor=3') return fail('internal', 500)
      return undefined
    })
    const { wrapper } = await mountPage(StocktakesPage, '/admin/stocktakes')
    await wrapper.find('[data-test="stocktakes-more"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="stocktakes-more-error"]').text()).toBe(messages.en.stocktakesAdmin.loadMoreError)
    expect(wrapper.findAll('[data-test="stocktake-row"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="stocktakes-more"]').exists()).toBe(true)
  })

  it('review shows cost unknown for a counted line without cost and the count in the summary', async () => {
    const noCost = { ...cola, last_cost: null, counted: '8.000', difference: '-1.000', value_impact: null }
    stubApi((url) => (url === '/api/admin/stocktakes/s1' ? json(review({}, [noCost, olma])) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.find('[data-test="count-tab-review"]').trigger('click')
    const line = wrapper.findAll('[data-test="review-line"]')[0]!
    expect(line.find('[data-test="review-cost-unknown"]').text()).toBe('Cost unknown')
    expect(line.find('[data-test="review-value"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="review-without-cost"]').text()).toContain('1 counted products have no purchase cost')
  })

  it('a posted review shows the applied difference and value per line', async () => {
    const applied = { ...cola, counted: '7.000', difference: '-2.000', value_impact: -10000 }
    stubApi((url) => (url === '/api/admin/stocktakes/s1' ? json(review({ status: 'posted' }, [applied, olma])) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.find('[data-test="count-tab-review"]').trigger('click')
    const line = wrapper.findAll('[data-test="review-line"]')[0]!
    expect(line.text()).toContain('Applied difference')
    expect(line.find('[data-test="review-difference"]').text()).toBe('-2 pcs')
    expect(line.text()).toContain('Applied value')
    expect(line.find('[data-test="review-value"]').text()).toContain('10')
  })

  it('a negative result on post marks the listed lines with a translated message and stays counting', async () => {
    const counted = [{ ...cola, counted: '0.000', difference: '-9.000', value_impact: -45000 }, { ...olma, counted: '5.000', difference: '0.000', value_impact: 0 }]
    stubApi((url) => {
      if (url === '/api/admin/stocktakes/s1') return json(review({}, counted))
      if (url === '/api/admin/stocktakes/s1/post') return json({ code: 'stocktake.negative_result', message: 'x', fields: { p1: 'negative' } }, 409)
      return undefined
    })
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await wrapper.find('[data-test="count-post"]').trigger('click')
    await wrapper.find('[data-test="count-post-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="count-error"]').text()).toBe(messages.en.errors.stocktake.negative_result)
    const lines = wrapper.findAll('[data-test="review-line"]')
    expect(lines[0]!.find('[data-test="review-negative"]').text()).toBe(messages.en.stocktakeCount.negativeLine)
    expect(lines[0]!.classes()).toContain('count-page__line--negative')
    expect(lines[1]!.find('[data-test="review-negative"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="count-post"]').exists()).toBe(true)
  })

  it('a second weighed scan waits: the typed weight goes to the first product, then the second prompt opens', async () => {
    const fetchFn = stubApi((url) => {
      if (url === '/api/admin/stocktakes/s1') return json(review({}, [cola, olma, nok]))
      if (url === '/api/staff/barcodes/333') return json(barcode('p3', true))
      if (url === '/api/admin/stocktakes/s1/lines/p2/add') return json({ ...olma, counted: '2' })
      if (url === '/api/admin/stocktakes/s1/lines/p3/add') return json({ ...nok, counted: '3' })
      return undefined
    })
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await scan(wrapper, '222')
    await scan(wrapper, '333')
    await flushPromises()
    expect(wrapper.find('[data-test="count-weigh"]').text()).toContain('Weigh Olma')
    await wrapper.find('[data-test="count-weigh-input"]').setValue('2')
    await wrapper.find('[data-test="count-weigh-add"]').trigger('click')
    await flushPromises()
    expect(bodyOf(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/lines/p2/add')[0]!)).toEqual({ delta: '2' })
    expect(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/lines/p3/add')).toHaveLength(0)
    expect(wrapper.find('[data-test="count-weigh"]').text()).toContain('Weigh Nok')
    expect((wrapper.find('[data-test="count-weigh-input"]').element as HTMLInputElement).value).toBe('')
  })

  it('closing a weight prompt resumes the queued scans', async () => {
    const fetchFn = stubApi((url) => (url === '/api/admin/stocktakes/s1/lines/p1/add' ? json({ ...cola, counted: '1.000' }) : undefined))
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    await scan(wrapper, '222')
    await scan(wrapper, '111')
    await flushPromises()
    expect(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/lines/p1/add')).toHaveLength(0)
    await wrapper.find('[data-test="count-weigh-close"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'POST', '/api/admin/stocktakes/s1/lines/p1/add')).toHaveLength(1)
    expect(wrapper.find('[data-test="count-weigh"]').exists()).toBe(false)
  })

  it('a piece count must be a multiple of the step; a weighed count only needs 3 decimals', async () => {
    const pack = { ...cola, step: '6.000', is_weighed: false }
    const fetchFn = stubApi((url) => {
      if (url === '/api/admin/stocktakes/s1') return json(review({}, [pack, olma]))
      if (url === '/api/admin/stocktakes/s1/lines/p1') return json({ ...pack, counted: '12.000' })
      if (url === '/api/admin/stocktakes/s1/lines/p2') return json({ ...olma, counted: '1.235' })
      return undefined
    })
    const { wrapper } = await mountPage(StocktakePage, '/admin/stocktakes/s1')
    const input = (index: number) => wrapper.findAll('[data-test="count-line-input"]')[index]!
    await input(0).setValue('7')
    await flushPromises()
    expect(calls(fetchFn, 'PUT', '/api/admin/stocktakes/s1/lines/p1')).toHaveLength(0)
    expect(wrapper.find('[data-test="count-error"]').text()).toBe(messages.en.errors.stocktake.qty_step)
    expect((input(0).element as HTMLInputElement).value).toBe('')
    await input(0).setValue('12')
    await flushPromises()
    expect(bodyOf(calls(fetchFn, 'PUT', '/api/admin/stocktakes/s1/lines/p1')[0]!)).toEqual({ counted: '12' })
    await wrapper.find('[data-test="count-filter-all"]').trigger('click')
    await input(1).setValue('1,235')
    await flushPromises()
    expect(bodyOf(calls(fetchFn, 'PUT', '/api/admin/stocktakes/s1/lines/p2')[0]!)).toEqual({ counted: '1.235' })
  })

  it('counts of non-weighed lines must be a multiple of the line step; weighed lines need at most 3 decimals', () => {
    expect(countProblem('1.5', countRule({ step: '1', is_weighed: false }))).toBe('stocktake.qty_step')
    expect(countProblem('2', countRule({ step: '1', is_weighed: false }))).toBeNull()
    expect(countProblem('1.5', countRule({ step: '0.001', is_weighed: true }))).toBeNull()
    expect(countProblem('1.2345', countRule({ step: '0.001', is_weighed: true }))).toBe('stocktake.qty_invalid')
    expect(countProblem('-1', countRule({ step: '0.001', is_weighed: true }))).toBe('stocktake.qty_invalid')
    expect(countProblem('3', countRule({ step: '6', is_weighed: false }))).toBe('stocktake.qty_step')
    expect(countProblem('0', countRule({ step: '6', is_weighed: false }))).toBeNull()
  })
})
