// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import HomePage from '../src/ui/customer/HomePage.vue'
import SearchPage from '../src/ui/customer/catalog/SearchPage.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import { addRecent, isSearchable, readRecent, recentSearchesKey } from '../src/core/domain/recentSearches'
import type { ProductCardData } from '../src/core/api/catalog'

const blank = { template: '<div />' }

function card(overrides: Partial<ProductCardData> = {}): ProductCardData {
  return { id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, availability: 'in', photo: null, ...overrides }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function searchedQueries(fetchFn: ReturnType<typeof vi.fn>): string[] {
  return fetchFn.mock.calls
    .map(([url]) => String(url))
    .filter((url) => url.startsWith('/api/catalog/search'))
    .map((url) => new URL(url, 'http://x').searchParams.get('q') ?? '')
}

type Handler = (q: string) => Response | Promise<Response>

function stubSearch(handler: Handler) {
  const fetchFn = vi.fn(async (url: string) => {
    if (url.startsWith('/api/catalog/search')) return handler(new URL(url, 'http://x').searchParams.get('q') ?? '')
    if (url === '/api/catalog/home') return json({ store: { name: 'Ali market' }, categories: [] })
    return json({ code: 'auth.not_signed_in', message: 'x', fields: null }, 401)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const found: Handler = (q) => json({ items: q === 'yoq' ? [] : [card({ name_uz: `Mahsulot ${q}` })], query: q })

async function mountAt(path: string) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: HomePage },
      { path: '/search', name: 'customer-search', component: SearchPage },
      { path: '/p/:id', name: 'customer-product', component: blank },
      { path: '/c/:id', name: 'customer-category', component: blank },
      { path: '/account', name: 'customer-account', component: blank },
      { path: '/account/sign-in', name: 'customer-sign-in', component: blank }
    ]
  })
  await router.push(path)
  const i18n = createI18n({ legacy: false, locale: 'uz', fallbackLocale, messages })
  const wrapper = mount({ template: '<router-view />' }, {
    attachTo: document.body,
    global: { plugins: [pinia, i18n, [Quasar, {}], router], stubs: { 'q-icon': true, 'q-spinner': true } }
  })
  await flushPromises()
  return { wrapper, router }
}

async function type(wrapper: Awaited<ReturnType<typeof mountAt>>['wrapper'], value: string) {
  await wrapper.get('[data-test="search-page-input"]').setValue(value)
}

async function settle() {
  vi.advanceTimersByTime(250)
  await flushPromises()
}

beforeEach(() => {
  localStorage.clear()
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('recent searches helpers', () => {
  it('puts the newest first, moves a repeat to the front, ignores blanks and keeps 8', () => {
    let list: string[] = []
    for (const q of ['sut', 'non', ' ', 'SUT', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7']) list = addRecent(list, q)
    expect(list).toEqual(['a7', 'a6', 'a5', 'a4', 'a3', 'a2', 'a1', 'SUT'])
  })

  it('reads nothing from broken or throwing storage', () => {
    expect(readRecent({ read: () => 'not json', write: () => undefined })).toEqual([])
    expect(readRecent({ read: () => { throw new Error('denied') }, write: () => undefined })).toEqual([])
    expect(readRecent({ read: () => JSON.stringify(['sut', 3, '']), write: () => undefined })).toEqual(['sut'])
  })

  it('needs two letters or digits, not counting apostrophes, spaces or punctuation', () => {
    const cases: [string, boolean][] = [
      ['a', false], [" o' ", false], ['oʻg', true], ['  ', false], ['o%', false], ['a.', false],
      ['o´', false], ['oʼ', false], ['o´g', true], ['a1', true], ['сы', true], ['%%', false]
    ]
    expect(cases.map(([text]) => isSearchable(text))).toEqual(cases.map(([, expected]) => expected))
  })

  it('drops older entries that are a prefix of the new one', () => {
    expect(addRecent(['kar', 'non', 'Kartosh', 'kartoshkalar'], 'kartoshka')).toEqual(['kartoshka', 'non', 'kartoshkalar'])
  })
})

describe('search page', () => {
  it('autofocuses the input and shows a start hint when nothing was searched', async () => {
    stubSearch(found)
    const { wrapper } = await mountAt('/search')
    expect(document.activeElement).toBe(wrapper.get('[data-test="search-page-input"]').element)
    expect(wrapper.find('[data-test="search-start"]').exists()).toBe(true)
  })

  it('waits 250 ms after the last keystroke and sends one request', async () => {
    const fetchFn = stubSearch(found)
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'su')
    await type(wrapper, 'sut')
    vi.advanceTimersByTime(249)
    await flushPromises()
    expect(searchedQueries(fetchFn)).toEqual([])
    expect(wrapper.find('[data-test="search-loading"]').exists()).toBe(true)
    await settle()
    expect(searchedQueries(fetchFn)).toEqual(['sut'])
    expect(wrapper.findAll('[data-test="product-card"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="search-results"]').text()).toContain('Mahsulot sut')
  })

  it('shows a small count line instead of a heading, only when there are results', async () => {
    stubSearch((q) => json({ items: q === 'sut' ? [card({ id: 'p1', name_uz: 'Sut' }), card({ id: 'p2', name_uz: 'Qatiq' }), card({ id: 'p3', name_uz: 'Qaymoq' })] : [], query: q }))
    const { wrapper } = await mountAt('/search')
    expect(wrapper.find('[data-test="search-count"]').exists()).toBe(false)
    await type(wrapper, 'sut')
    await settle()
    expect(wrapper.get('[data-test="search-count"]').text()).toBe('3 ta mahsulot')
    expect(wrapper.text()).not.toContain('Topilgan mahsulotlar')
    expect(wrapper.find('.search__results h2').exists()).toBe(false)
    await type(wrapper, 'xyz')
    await settle()
    expect(wrapper.find('[data-test="search-empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="search-count"]').exists()).toBe(false)
  })

  it('drops a slower earlier response', async () => {
    const pending: Record<string, (r: Response) => void> = {}
    stubSearch((q) => new Promise((resolve) => { pending[q] = resolve }))
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'kar')
    await settle()
    await type(wrapper, 'non')
    await settle()
    pending.non?.(json({ items: [card({ id: 'p2', name_uz: 'Patir non' })], query: 'non' }))
    await flushPromises()
    pending.kar?.(json({ items: [card({ id: 'p1', name_uz: 'Kartoshka' })], query: 'kar' }))
    await flushPromises()
    const text = wrapper.get('[data-test="search-results"]').text()
    expect(text).toContain('Patir non')
    expect(text).not.toContain('Kartoshka')
  })

  it('drops a response for the previous text that arrives while the next text is debouncing', async () => {
    const pending: Record<string, (r: Response) => void> = {}
    stubSearch((q) => new Promise((resolve) => { pending[q] = resolve }))
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'kar')
    await settle()
    await type(wrapper, 'non')
    pending.kar?.(json({ items: [card({ id: 'p1', name_uz: 'Kartoshka' })], query: 'kar' }))
    await flushPromises()
    expect(wrapper.find('[data-test="search-results"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="search-loading"]').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('Kartoshka')
    await settle()
    pending.non?.(json({ items: [card({ id: 'p2', name_uz: 'Patir non' })], query: 'non' }))
    await flushPromises()
    expect(wrapper.get('[data-test="search-results"]').text()).toContain('Patir non')
  })

  it('sends no request when the page is left during the debounce', async () => {
    const fetchFn = stubSearch(found)
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'sut')
    wrapper.unmount()
    await settle()
    expect(searchedQueries(fetchFn)).toEqual([])
  })

  it('ignores query changes once the route is no longer search', async () => {
    const fetchFn = stubSearch(found)
    const { wrapper, router } = await mountAt('/search?q=sut')
    expect(searchedQueries(fetchFn)).toEqual(['sut'])
    await router.push('/p/p1?q=non')
    await flushPromises()
    expect(searchedQueries(fetchFn)).toEqual(['sut'])
    expect(wrapper.find('[data-test="search-page-input"]').exists()).toBe(false)
  })

  it('labels the clear button and announces the result count once per settled search', async () => {
    localStorage.setItem(recentSearchesKey, JSON.stringify(['sut']))
    stubSearch(found)
    const { wrapper } = await mountAt('/search')
    expect(wrapper.get('[data-test="recent-clear"]').attributes('aria-label')).toBe('Oxirgi qidiruvlarni tozalash')
    expect(wrapper.get('input').attributes('autofocus')).toBeUndefined()
    const live = wrapper.get('[data-test="search-announce"]')
    expect(live.attributes('role')).toBe('status')
    expect(live.attributes('aria-live')).toBe('polite')
    expect(wrapper.findAll('[role="status"]')).toHaveLength(1)
    await type(wrapper, 'sut')
    expect(live.text()).toBe('')
    await settle()
    expect(live.text()).toBe('1 ta mahsulot topildi.')
    await type(wrapper, 'yoq')
    expect(live.text()).toBe('')
    await settle()
    expect(live.text()).toBe('«yoq» boʻyicha hech narsa topilmadi.')
  })

  it('keeps q in the URL with replace and restores it on load and back', async () => {
    const fetchFn = stubSearch(found)
    const { wrapper, router } = await mountAt('/')
    await router.push('/search?q=non')
    await flushPromises()
    expect((wrapper.get('[data-test="search-page-input"]').element as HTMLInputElement).value).toBe('non')
    expect(searchedQueries(fetchFn)).toEqual(['non'])
    await type(wrapper, 'su')
    await flushPromises()
    await type(wrapper, 'sut')
    await flushPromises()
    expect(router.currentRoute.value.query.q).toBe('non')
    await settle()
    expect(router.currentRoute.value.query.q).toBe('sut')
    await router.push('/search?q=yog')
    await flushPromises()
    expect((wrapper.get('[data-test="search-page-input"]').element as HTMLInputElement).value).toBe('yog')
    router.back()
    await flushPromises()
    expect(router.currentRoute.value.query.q).toBe('sut')
    expect((wrapper.get('[data-test="search-page-input"]').element as HTMLInputElement).value).toBe('sut')
    router.back()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('customer-home')
  })

  it('home search field opens /search?q=', async () => {
    stubSearch(found)
    const { wrapper, router } = await mountAt('/')
    await wrapper.get('[data-test="search-input"]').setValue(' sut ')
    await wrapper.get('[data-test="search-form"]').trigger('submit')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/search?q=sut')
    expect(wrapper.findAll('[data-test="product-card"]')).toHaveLength(1)
  })

  it('shows the short-query note without a request and the empty state with a hint', async () => {
    const fetchFn = stubSearch(found)
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'a')
    await settle()
    expect(wrapper.find('[data-test="search-short"]').exists()).toBe(true)
    expect(searchedQueries(fetchFn)).toEqual([])
    await type(wrapper, 'yoq')
    await settle()
    expect(wrapper.get('[data-test="search-empty"]').text()).toContain('«yoq»')
    expect(wrapper.find('[data-test="search-empty-hint"]').exists()).toBe(true)
    expect(localStorage.getItem(recentSearchesKey)).toBeNull()
  })

  it('does not save debounced searches while typing, only the submitted one', async () => {
    stubSearch(found)
    const { wrapper } = await mountAt('/search')
    for (const value of ['kar', 'karto', 'kartosh', 'kartoshka']) {
      await type(wrapper, value)
      await settle()
    }
    expect(localStorage.getItem(recentSearchesKey)).toBeNull()
    await wrapper.get('[data-test="search-page-form"]').trigger('submit')
    await flushPromises()
    expect(JSON.parse(localStorage.getItem(recentSearchesKey) ?? '[]')).toEqual(['kartoshka'])
  })

  it('saves the shown search when leaving the page or tapping a result, replacing its prefixes', async () => {
    localStorage.setItem(recentSearchesKey, JSON.stringify(['kar']))
    stubSearch(found)
    const { wrapper, router } = await mountAt('/search')
    for (const value of ['karto', 'kartoshka']) {
      await type(wrapper, value)
      await settle()
    }
    await router.push('/')
    await flushPromises()
    expect(JSON.parse(localStorage.getItem(recentSearchesKey) ?? '[]')).toEqual(['kartoshka'])
    await router.push('/search')
    await flushPromises()
    await type(wrapper, 'non')
    await settle()
    await wrapper.get('[data-test="product-card"]').trigger('click')
    expect(JSON.parse(localStorage.getItem(recentSearchesKey) ?? '[]')).toEqual(['non', 'kartoshka'])
  })

  it('does not save a search that is still debouncing or found nothing when leaving', async () => {
    stubSearch(found)
    const { wrapper, router } = await mountAt('/search')
    await type(wrapper, 'yoq')
    await settle()
    await type(wrapper, 'sut')
    await router.push('/')
    await flushPromises()
    expect(localStorage.getItem(recentSearchesKey)).toBeNull()
  })

  it('saves submits and chip taps, orders and dedupes them, shows chips and clears', async () => {
    const fetchFn = stubSearch(found)
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'sut')
    await wrapper.get('[data-test="search-page-form"]').trigger('submit')
    await flushPromises()
    await type(wrapper, 'yoq')
    await wrapper.get('[data-test="search-page-form"]').trigger('submit')
    await flushPromises()
    await type(wrapper, 'sut')
    await wrapper.get('[data-test="search-page-form"]').trigger('submit')
    await flushPromises()
    await type(wrapper, '')
    await flushPromises()
    expect(wrapper.findAll('[data-test="recent-chip"]').map((chip) => chip.text())).toEqual(['sut', 'yoq'])
    expect(JSON.parse(localStorage.getItem(recentSearchesKey) ?? '[]')).toEqual(['sut', 'yoq'])
    await wrapper.findAll('[data-test="recent-chip"]')[1]?.trigger('click')
    await flushPromises()
    expect((wrapper.get('[data-test="search-page-input"]').element as HTMLInputElement).value).toBe('yoq')
    expect(searchedQueries(fetchFn).at(-1)).toBe('yoq')
    await type(wrapper, '')
    await wrapper.get('[data-test="recent-clear"]').trigger('click')
    expect(wrapper.find('[data-test="recent-chip"]').exists()).toBe(false)
    expect(localStorage.getItem(recentSearchesKey)).toBe('[]')
  })

  it('keeps at most 8 recent searches', async () => {
    localStorage.setItem(recentSearchesKey, JSON.stringify(['q1', 'q2', 'q3', 'q4', 'q5', 'q6', 'q7', 'q8']))
    stubSearch(found)
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'q9')
    await wrapper.get('[data-test="search-page-form"]').trigger('submit')
    await flushPromises()
    await type(wrapper, '')
    const chips = wrapper.findAll('[data-test="recent-chip"]').map((chip) => chip.text())
    expect(chips).toHaveLength(8)
    expect(chips[0]).toBe('q9')
    expect(chips).not.toContain('q8')
  })

  it('works when storage throws', async () => {
    vi.stubGlobal('localStorage', { getItem: () => { throw new Error('denied') }, setItem: () => { throw new Error('denied') } })
    stubSearch(found)
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'sut')
    await wrapper.get('[data-test="search-page-form"]').trigger('submit')
    await flushPromises()
    expect(wrapper.findAll('[data-test="product-card"]')).toHaveLength(1)
    await type(wrapper, '')
    expect(wrapper.findAll('[data-test="recent-chip"]').map((chip) => chip.text())).toEqual(['sut'])
  })

  it.each([
    ['catalog.too_many_searches', 429, 'Juda koʻp qidiruv'],
    ['catalog.search_query_too_long', 422, 'Soʻrov juda uzun']
  ])('shows the %s message', async (code, status, text) => {
    stubSearch(() => json({ code, message: 'x', fields: null }, status))
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'sut')
    await settle()
    expect(wrapper.get('[data-test="search-error"]').text()).toContain(text)
    expect(wrapper.find('[data-test="search-retry"]').exists()).toBe(false)
    expect(localStorage.getItem(recentSearchesKey)).toBeNull()
  })

  it('offers retry after an unknown failure and recovers', async () => {
    let fail = true
    stubSearch((q) => (fail ? json({ code: 'server.error', message: 'x', fields: null }, 500) : found(q)))
    const { wrapper } = await mountAt('/search')
    await type(wrapper, 'sut')
    await settle()
    expect(wrapper.get('[data-test="search-error"]').text()).toContain('Yuklab boʻlmadi')
    fail = false
    await wrapper.get('[data-test="search-retry"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="product-card"]')).toHaveLength(1)
  })

  it('never renders stock numbers', async () => {
    stubSearch(() => json({ items: [{ ...card(), stock: 9137, on_hand: '4321.000' }], query: 'kar' }))
    const { wrapper } = await mountAt('/search?q=kar')
    expect(wrapper.findAll('[data-test="product-card"]')).toHaveLength(1)
    expect(wrapper.html()).not.toContain('9137')
    expect(wrapper.html()).not.toContain('4321')
    expect(wrapper.text()).toContain('Bor')
  })
})
