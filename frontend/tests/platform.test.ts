// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import type { Component } from 'vue'
import { messages } from '../src/core/i18n'
import { routes } from '../src/router/routes'
import { installGuards } from '../src/router/guards'
import { api } from '../src/core/api/client'
import { usePlatformStore } from '../src/core/stores/platform'
import { useSessionStore } from '../src/core/stores/session'
import {
  generateOwnerPassword,
  ownerPasswordAlphabet,
  shopAddressPreview,
  shopSlugMaxLength,
  suggestShopSlug
} from '../src/core/domain/shopSlug'
import ShopsPage from '../src/ui/platform/ShopsPage.vue'
import ShopNewPage from '../src/ui/platform/ShopNewPage.vue'
import ShopPage from '../src/ui/platform/ShopPage.vue'
import PlatformLoginPage from '../src/ui/platform/PlatformLoginPage.vue'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const fail = (code: string, status: number, fields: Record<string, string> | null = null) => json({ code, message: code, fields }, status)

const shop = (over: Record<string, unknown> = {}) => ({
  id: 's1',
  slug: 'ali-market',
  name: 'Ali Market',
  active: true,
  created_at: '2026-11-19T05:30:00Z',
  domains: [{ id: 'd1', host: 'ali-market.example.test' }, { id: 'd2', host: 'ali.test' }],
  default_host: 'ali-market.example.test',
  owner_username: 'ali',
  counts: { products: 12, customers: 34, orders_30d: 56 },
  ...over
})

type Handler = (url: string, init?: RequestInit) => Response

function stubFetch(handler: Handler) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => handler(url, init))
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function calls(fetchFn: ReturnType<typeof stubFetch>, method: string) {
  return fetchFn.mock.calls
    .filter(([, init]) => (init?.method ?? 'GET') === method)
    .map(([url, init]) => ({ url, body: typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : null }))
}

function testRouter() {
  const empty = { template: '<div />' }
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/platform', name: 'platform-shops', component: empty },
      { path: '/platform/login', name: 'platform-login', component: empty },
      { path: '/platform/shops/new', name: 'platform-shop-new', component: empty },
      { path: '/platform/shops/:id', name: 'platform-shop', component: empty }
    ]
  })
}

async function mountPage(page: Component, path: string) {
  const router = testRouter()
  await router.push(path)
  const wrapper = mount(page, {
    global: { plugins: [createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), router], stubs: { 'q-icon': true, 'q-spinner': true } }
  })
  await flushPromises()
  return { wrapper, router }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('shop slug helper', () => {
  const cases: [string, string][] = [
    ['Ali Market', 'ali-market'],
    ['  Oʻzbek Gʻalla  ', 'ozbek-galla'],
    ["O'zbegim g’isht", 'ozbegim-gisht'],
    ['Shirin Choy', 'shirin-choy'],
    ['Ширин Чой', 'shirin-choy'],
    ['Ўзбек Ғалла Қишлоқ Ҳаёт', 'ozbek-galla-qishloq-hayot'],
    ['Магазин №1 «Ёлка»', 'magazin-1-yolka'],
    ['--Zara & Sam--', 'zara-sam'],
    ['', '']
  ]
  it.each(cases)('turns %j into %j', (name, slug) => {
    expect(suggestShopSlug(name)).toBe(slug)
  })

  it('cuts at the max length without a trailing hyphen', () => {
    const slug = suggestShopSlug(`${'a'.repeat(shopSlugMaxLength - 1)} bcd`)
    expect(slug).toBe('a'.repeat(shopSlugMaxLength - 1))
    expect(suggestShopSlug('b'.repeat(80))).toHaveLength(shopSlugMaxLength)
  })

  it('previews the address from another shop default host, else just the slug', () => {
    expect(shopAddressPreview('zara', [{ slug: 'ali-market', default_host: 'ali-market.example.test' }])).toBe('zara.example.test')
    expect(shopAddressPreview('zara', [{ slug: 'ali-market', default_host: null }])).toBe('zara')
  })
})

describe('owner password generator', () => {
  it('makes 14 characters from the alphabet and differs between calls', () => {
    const first = generateOwnerPassword()
    expect(first).toHaveLength(14)
    expect(Array.from(first).every((char) => ownerPasswordAlphabet.includes(char))).toBe(true)
    expect(generateOwnerPassword()).not.toBe(first)
    expect(generateOwnerPassword(() => 0)).toBe(ownerPasswordAlphabet.charAt(0).repeat(14))
  })
})

describe('platform session', () => {
  it('a 401 signs the platform out without refreshing or touching the shop session', async () => {
    const fetchFn = stubFetch(() => fail('platform.auth_required', 401))
    setActivePinia(createPinia())
    const lost = vi.fn()
    api.setOnSessionLost(lost)
    const session = useSessionStore()
    session.$patch({ status: 'signed_in', me: { id: 'u1', store_id: 's1', username: 'sam', phone: null, roles: ['owner'], locale: 'uz' } })
    const platform = usePlatformStore()
    await platform.ensureLoaded()
    api.setOnSessionLost(undefined)
    expect(platform.session).toBe('signedOut')
    expect(session.status).toBe('signed_in')
    expect(lost).not.toHaveBeenCalled()
    expect(fetchFn.mock.calls.map(([url]) => url)).toEqual(['/api/platform/me'])
  })

  it('an expired-session code on a platform route still never calls the shop refresh', async () => {
    const fetchFn = stubFetch(() => fail('auth.session_expired', 401))
    setActivePinia(createPinia())
    const platform = usePlatformStore()
    platform.$patch({ session: 'signedIn', username: 'root' })
    await platform.loadShops()
    expect(platform.session).toBe('signedOut')
    expect(platform.shops).toEqual([])
    expect(fetchFn.mock.calls.map(([url]) => url)).toEqual(['/api/platform/shops'])
  })

  it('404 platform.not_here marks the address as not the platform; 200 signs in', async () => {
    stubFetch(() => fail('platform.not_here', 404))
    setActivePinia(createPinia())
    await usePlatformStore().ensureLoaded()
    expect(usePlatformStore().session).toBe('notHere')
    stubFetch(() => json({ username: 'root' }))
    setActivePinia(createPinia())
    await usePlatformStore().ensureLoaded()
    expect(usePlatformStore().session).toBe('signedIn')
    expect(usePlatformStore().username).toBe('root')
  })

  it('sign-out clears the shops and the one-time credentials', async () => {
    stubFetch(() => new Response(null, { status: 204 }))
    setActivePinia(createPinia())
    const platform = usePlatformStore()
    platform.$patch({ session: 'signedIn', username: 'root', shops: [shop()], listState: 'ready', credentials: { shopId: 's1', username: 'ali', password: 'x' } })
    await platform.logout()
    expect(platform.session).toBe('signedOut')
    expect(platform.shops).toEqual([])
    expect(platform.credentials).toBeNull()
    expect(platform.username).toBeNull()
  })

  it('drops a shops response that arrives after sign-out', async () => {
    let release: (value: Response) => void = () => undefined
    vi.stubGlobal('fetch', vi.fn((url: string) => (url.endsWith('/shops') ? new Promise<Response>((resolve) => (release = resolve)) : Promise.resolve(new Response(null, { status: 204 })))))
    setActivePinia(createPinia())
    const platform = usePlatformStore()
    platform.$patch({ session: 'signedIn', username: 'root' })
    const pending = platform.loadShops()
    await platform.logout()
    release(json({ items: [shop()] }))
    await pending
    expect(platform.shops).toEqual([])
  })
})

describe('platform guard', () => {
  async function go(path: string, me: Response) {
    stubFetch((url) => (url === '/api/platform/me' ? me : fail('not_found', 404)))
    setActivePinia(createPinia())
    const empty = { template: '<div />' }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: routes.map((route) => ({ ...route, component: empty, children: route.children?.map((child) => ({ ...child, component: empty })) })) as typeof routes
    })
    installGuards(router, () => 'test')
    await router.push(path)
    return router.currentRoute.value.fullPath
  }

  it('sends signed-out visitors to the platform sign-in', async () => {
    expect(await go('/platform', fail('platform.auth_required', 401))).toBe('/platform/login')
    expect(await go('/platform/shops/s1', fail('platform.auth_required', 401))).toBe('/platform/login')
  })

  it('shows the not-the-platform page when the address is not the platform', async () => {
    expect(await go('/platform', fail('platform.not_here', 404))).toBe('/platform/not-here')
    expect(await go('/platform/login', fail('platform.not_here', 404))).toBe('/platform/not-here')
  })

  it('lets a signed-in owner in and keeps them off the sign-in and not-here pages', async () => {
    expect(await go('/platform/shops/new', json({ username: 'root' }))).toBe('/platform/shops/new')
    expect(await go('/platform/login', json({ username: 'root' }))).toBe('/platform')
    expect(await go('/platform/not-here', json({ username: 'root' }))).toBe('/platform')
  })
})

describe('platform sign-in page', () => {
  it('names the missing field, then shows the bad-credentials text', async () => {
    const fetchFn = stubFetch(() => fail('platform.bad_credentials', 401))
    setActivePinia(createPinia())
    usePlatformStore().$patch({ session: 'signedOut' })
    const { wrapper } = await mountPage(PlatformLoginPage, '/platform/login')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[data-test="platform-login-missing"]').text()).toBe('Loginni kiriting.')
    expect(fetchFn).not.toHaveBeenCalled()
    await wrapper.get('[data-test="platform-username-input"]').setValue('root')
    await wrapper.get('[data-test="platform-password"]').setValue('wrong')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="platform-login-error"]').text()).toBe('Login yoki parol notoʻgʻri.')
  })
})

describe('shops page', () => {
  it('renders counters, status and the address link opening in a new tab', async () => {
    stubFetch(() => json({ items: [shop(), shop({ id: 's2', slug: 'zara', name: 'Zara', active: false, default_host: null })] }))
    setActivePinia(createPinia())
    usePlatformStore().$patch({ session: 'signedIn', username: 'root' })
    const { wrapper } = await mountPage(ShopsPage, '/platform')
    const rows = wrapper.findAll('[data-test="shop-row"]')
    expect(rows).toHaveLength(2)
    const first = rows[0]!
    expect(first.get('[data-test="shop-name"]').text()).toBe('Ali Market')
    expect(first.get('[data-test="shop-slug"]').text()).toBe('ali-market')
    expect(first.get('[data-test="shop-status"]').text()).toBe('Faol')
    expect(first.get('[data-test="count-products"]').text()).toBe('12')
    expect(first.get('[data-test="count-customers"]').text()).toBe('34')
    expect(first.get('[data-test="count-orders"]').text()).toBe('56')
    expect(first.get('[data-test="shop-owner"]').text()).toBe('Egasi: ali')
    const link = first.get('[data-test="shop-address"]')
    expect(link.attributes('href')).toBe('https://ali-market.example.test/')
    expect(link.attributes('target')).toBe('_blank')
    expect(rows[1]!.get('[data-test="shop-status"]').text()).toBe('Oʻchirilgan')
    expect(rows[1]!.find('[data-test="shop-address"]').exists()).toBe(false)
  })

  it('shows the empty and the error states', async () => {
    stubFetch(() => json({ items: [] }))
    setActivePinia(createPinia())
    usePlatformStore().$patch({ session: 'signedIn' })
    const empty = await mountPage(ShopsPage, '/platform')
    expect(empty.wrapper.get('[data-test="shops-empty"]').text()).toContain('Hali doʻkon yoʻq')
    stubFetch(() => fail('internal', 500))
    setActivePinia(createPinia())
    usePlatformStore().$patch({ session: 'signedIn' })
    const broken = await mountPage(ShopsPage, '/platform')
    expect(broken.wrapper.find('[data-test="shops-error"]').exists()).toBe(true)
    expect(broken.wrapper.find('[data-test="shops-list"]').exists()).toBe(false)
  })
})

describe('new shop form', () => {
  async function open(create: () => Response) {
    const fetchFn = stubFetch((url, init) => (init?.method === 'POST' ? create() : json({ items: [shop()] })))
    setActivePinia(createPinia())
    usePlatformStore().$patch({ session: 'signedIn', username: 'root' })
    const mounted = await mountPage(ShopNewPage, '/platform/shops/new')
    return { ...mounted, fetchFn }
  }

  it('suggests the slug from the name until the slug is edited, and previews the address', async () => {
    const { wrapper } = await open(() => json(shop(), 201))
    const slug = () => (wrapper.get('[data-test="shop-slug"]').element as HTMLInputElement).value
    await wrapper.get('[data-test="shop-name"]').setValue('Zara Doʻkoni')
    expect(slug()).toBe('zara-dokoni')
    expect(wrapper.get('[data-test="shop-address-preview"]').text()).toBe('Manzil: zara-dokoni.example.test')
    await wrapper.get('[data-test="shop-slug"]').setValue('zara')
    await wrapper.get('[data-test="shop-name"]').setValue('Zara Savdo')
    expect(slug()).toBe('zara')
  })

  it('names the first missing field without sending, and generates a 14-character password', async () => {
    const { wrapper, fetchFn } = await open(() => json(shop(), 201))
    await wrapper.get('form').trigger('submit')
    expect(wrapper.get('[data-test="shop-new-missing"]').text()).toBe('Doʻkon nomini kiriting.')
    expect(calls(fetchFn, 'POST')).toHaveLength(0)
    await wrapper.get('[data-test="shop-owner_password-generate"]').trigger('click')
    const input = wrapper.get('[data-test="shop-owner_password"]').element as HTMLInputElement
    expect(input.value).toHaveLength(14)
    expect(input.type).toBe('text')
  })

  async function fill(wrapper: Awaited<ReturnType<typeof open>>['wrapper']) {
    await wrapper.get('[data-test="shop-name"]').setValue('Zara')
    await wrapper.get('[data-test="shop-owner_username"]').setValue('zara')
    await wrapper.get('[data-test="shop-owner_password"]').setValue('Secret-pass-14')
  }

  it('shows 422 field errors and maps conflict codes to the slug and domain fields', async () => {
    let response = fail('validation', 422, { owner_password: 'too_short', name: 'required' })
    const { wrapper, router } = await open(() => response)
    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="shop-owner_password-error"]').text()).not.toBe('')
    expect(wrapper.get('[data-test="shop-name-error"]').text()).not.toBe('')
    expect(wrapper.find('[data-test="shop-new-error"]').exists()).toBe(false)
    response = fail('platform.slug_taken', 409)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="shop-slug-error"]').text()).toBe('Bu qisqa nom band. Boshqasini tanlang.')
    expect(wrapper.find('[data-test="shop-name-error"]').exists()).toBe(false)
    response = fail('platform.host_taken', 409)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.get('[data-test="shop-domains-error"]').text()).toBe('Bu domen boshqa doʻkonga ulangan.')
    expect(router.currentRoute.value.name).toBe('platform-shop-new')
    expect(usePlatformStore().credentials).toBeNull()
  })

  it('on success goes to the shop and shows the owner credentials once', async () => {
    const created = shop({ id: 's9', slug: 'zara', name: 'Zara', owner_username: 'zara', default_host: 'zara.example.test', domains: [] })
    const { wrapper, router, fetchFn } = await open(() => json(created, 201))
    await fill(wrapper)
    await wrapper.get('[data-test="shop-domains"]').setValue(' zara.test ')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(calls(fetchFn, 'POST')[0]).toEqual({
      url: '/api/platform/shops',
      body: { slug: 'zara', name: 'Zara', owner_username: 'zara', owner_password: 'Secret-pass-14', domains: ['zara.test'] }
    })
    expect(router.currentRoute.value.fullPath).toBe('/platform/shops/s9')
    const detail = mount(ShopPage, {
      global: { plugins: [createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), router], stubs: { 'q-icon': true, 'q-spinner': true } }
    })
    await flushPromises()
    const block = detail.get('[data-test="shop-credentials"]')
    expect(block.get('[data-test="shop-credentials-text"]').text()).toContain('zara')
    expect(block.get('[data-test="shop-credentials-text"]').text()).toContain('Secret-pass-14')
    expect(block.text()).toContain('Parol boshqa koʻrsatilmaydi')
    detail.unmount()
    const again = mount(ShopPage, {
      global: { plugins: [createI18n({ legacy: false, locale: 'uz', fallbackLocale: 'ru', messages }), router], stubs: { 'q-icon': true, 'q-spinner': true } }
    })
    await flushPromises()
    expect(again.find('[data-test="shop-credentials"]').exists()).toBe(false)
    expect(again.text()).not.toContain('Secret-pass-14')
  })
})

describe('shop detail', () => {
  async function open(handler: Handler) {
    const fetchFn = stubFetch(handler)
    setActivePinia(createPinia())
    usePlatformStore().$patch({ session: 'signedIn', username: 'root', shops: [shop()], listState: 'ready' })
    const mounted = await mountPage(ShopPage, '/platform/shops/s1')
    return { ...mounted, fetchFn }
  }

  it('deactivating needs a confirmation and a failed request leaves the shop active', async () => {
    let response = fail('internal', 500)
    const { wrapper, fetchFn } = await open(() => response)
    await wrapper.get('[data-test="shop-deactivate"]').trigger('click')
    expect(calls(fetchFn, 'PATCH')).toHaveLength(0)
    expect(wrapper.get('[data-test="shop-deactivate-confirm"]').text()).toContain('Doʻkon vaqtincha oʻchiriladi: mijozlar va xodimlar kira olmaydi.')
    await wrapper.get('[data-test="shop-deactivate-cancel"]').trigger('click')
    expect(wrapper.find('[data-test="shop-deactivate-confirm"]').exists()).toBe(false)
    expect(calls(fetchFn, 'PATCH')).toHaveLength(0)
    await wrapper.get('[data-test="shop-deactivate"]').trigger('click')
    await wrapper.get('[data-test="shop-deactivate-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="shop-status"]').text()).toBe('Faol')
    expect(wrapper.find('[data-test="shop-update-error"]').exists()).toBe(true)
    response = json(shop({ active: false }))
    await wrapper.get('[data-test="shop-deactivate-yes"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'PATCH').at(-1)).toEqual({ url: '/api/platform/shops/s1', body: { active: false } })
    expect(wrapper.get('[data-test="shop-status"]').text()).toBe('Oʻchirilgan')
    expect(wrapper.find('[data-test="shop-activate"]').exists()).toBe(true)
  })

  it('adds and removes a custom domain and shows a taken-host error', async () => {
    const { wrapper, fetchFn } = await open((url, init) => {
      if (init?.method === 'DELETE') return json(shop({ domains: [{ id: 'd1', host: 'ali-market.example.test' }] }))
      const host = (JSON.parse(String(init?.body)) as { host: string }).host
      if (host === 'taken.test') return fail('platform.host_taken', 409)
      return json(shop({ domains: [...shop().domains, { id: 'd3', host }] }), 201)
    })
    expect(wrapper.findAll('[data-test="shop-domain"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="shop-default-address"]').attributes('href')).toBe('https://ali-market.example.test/')
    expect(wrapper.get('[data-test="shop-domain-help"]').text()).toBe('Domen DNS yozuvi platforma serveriga qaratilgan boʻlishi kerak.')
    await wrapper.get('[data-test="shop-new-domain"]').setValue('taken.test')
    await wrapper.get('[data-test="shop-domain-add"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="shop-domain-error"]').text()).toBe('Bu domen boshqa doʻkonga ulangan.')
    expect(wrapper.findAll('[data-test="shop-domain"]')).toHaveLength(1)
    await wrapper.get('[data-test="shop-new-domain"]').setValue('new.test')
    await wrapper.get('[data-test="shop-domain-add"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'POST').at(-1)).toEqual({ url: '/api/platform/shops/s1/domains', body: { host: 'new.test' } })
    expect(wrapper.findAll('[data-test="shop-domain"]')).toHaveLength(2)
    await wrapper.findAll('[data-test="shop-domain-remove"]')[0]!.trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'DELETE')[0]?.url).toBe('/api/platform/shops/s1/domains/d2')
    expect(wrapper.findAll('[data-test="shop-domain"]')).toHaveLength(0)
  })

  it('saves a changed name and changes the owner password', async () => {
    const { wrapper, fetchFn } = await open((url, init) => (init?.method === 'PATCH' ? json(shop({ name: 'Ali Savdo' })) : new Response(null, { status: 204 })))
    await wrapper.get('[data-test="shop-detail-name"]').setValue('Ali Savdo')
    await wrapper.get('[data-test="shop-save-name"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'PATCH')[0]).toEqual({ url: '/api/platform/shops/s1', body: { name: 'Ali Savdo' } })
    await wrapper.get('[data-test="shop-password-save"]').trigger('click')
    expect(wrapper.find('[data-test="shop-password-missing"]').exists()).toBe(true)
    await wrapper.get('[data-test="shop-owner-new-password"]').setValue('New-secret-pass')
    await wrapper.get('[data-test="shop-password-save"]').trigger('click')
    await flushPromises()
    expect(calls(fetchFn, 'POST')[0]).toEqual({ url: '/api/platform/shops/s1/owner-password', body: { password: 'New-secret-pass' } })
    expect(wrapper.find('[data-test="shop-password-saved"]').exists()).toBe(true)
  })
})
