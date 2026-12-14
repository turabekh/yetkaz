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
import CartPage from '../src/ui/customer/cart/CartPage.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import { cartApi, type CartApi, type CartLine, type CartView } from '../src/core/api/cart'
import { createApiClient } from '../src/core/api/client'
import type { ProductCardData } from '../src/core/api/catalog'
import { cartOwner, lineTotal, withOverlay } from '../src/core/domain/cart'
import { useCartStore } from '../src/core/stores/cart'
import { useSessionStore } from '../src/core/stores/session'
import { fakeWebApp } from './telegramFake'

const blank = { template: '<div />' }

function card(overrides: Partial<ProductCardData> = {}): ProductCardData {
  return { id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, availability: 'in', photo: null, ...overrides }
}

function line(overrides: Partial<CartLine> = {}): CartLine {
  return { product_id: 'p1', name_uz: 'Kartoshka', name_ru: 'Картофель', unit: 'kg', step: '0.500', is_weighed: true, price: 12000, qty: '2.000', line_total: 24000, availability: 'in', photo: null, flag: null, ...overrides }
}

function view(lines: CartLine[]): CartView {
  const live = lines.filter((item) => item.flag === null)
  return { lines, count: lines.length, subtotal: live.reduce((sum, item) => sum + item.line_total, 0), unavailable_count: lines.length - live.length }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const notSignedIn = () => json({ code: 'auth.not_signed_in', message: 'x', fields: null }, 401)
const customer = { id: 'u1', store_id: 's1', username: null, phone: '+998901234567', roles: ['customer'], locale: 'uz' }

interface Backend {
  cart: CartView
  me: (() => Response) | null
  failPut: string | null
  puts: { id: string; qty: string }[]
  cartGets: number
}

function backend(initial: CartView = view([])): Backend {
  const state: Backend = { cart: initial, me: null, failPut: null, puts: [], cartGets: 0 }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/auth/me') return state.me ? state.me() : notSignedIn()
    if (url === '/api/auth/customer/login') {
      state.me = () => json(customer)
      return json(customer)
    }
    if (url === '/api/cart') {
      if (init?.method === 'DELETE') {
        state.cart = view([])
        return json(state.cart)
      }
      state.cartGets += 1
      return json(state.cart)
    }
    if (url.startsWith('/api/cart/items/')) {
      const id = url.slice('/api/cart/items/'.length)
      if (init?.method === 'DELETE') {
        state.cart = view(state.cart.lines.filter((item) => item.product_id !== id))
        return json(state.cart)
      }
      const qty = (JSON.parse(String(init?.body)) as { qty: string }).qty
      state.puts.push({ id, qty })
      if (state.failPut) return json({ code: state.failPut, message: 'x', fields: null }, state.failPut === 'cart.too_many_writes' ? 429 : 422)
      const existing = state.cart.lines.find((item) => item.product_id === id)
      const base = existing ?? line({ product_id: id })
      const next = { ...base, qty: Number(qty).toFixed(3), line_total: lineTotal(base.price, qty) }
      state.cart = view(existing ? state.cart.lines.map((item) => (item.product_id === id ? next : item)) : [...state.cart.lines, next])
      return json(state.cart)
    }
    if (url === '/api/catalog/home') return json({ store: { name: 'Ali market' }, categories: [] })
    if (url === '/api/catalog/categories/c1') return json({ category: { id: 'c1', name_uz: 'Sabzavot', name_ru: 'Овощи', parent_id: null }, children: [], breadcrumbs: [] })
    if (url.startsWith('/api/catalog/categories/c1/products')) return json({ items: [card(), card({ id: 'p9', name_uz: 'Piyoz', availability: 'out' })], next_cursor: null })
    if (url === '/api/catalog/products/p1') return json({ product: { ...card(), photos: [], breadcrumbs: [] } })
    return json({ code: 'not_found', message: 'x', fields: null }, 404)
  }))
  return state
}

async function mountAt(path: string, locale = 'uz') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/',
        component: CustomerLayout,
        children: [
          { path: '', name: 'customer-home', component: HomePage },
          { path: 'c/:id', name: 'customer-category', component: CategoryPage },
          { path: 'p/:id', name: 'customer-product', component: ProductPage },
          { path: 'search', name: 'customer-search', component: blank },
          { path: 'cart', name: 'customer-cart', component: CartPage },
          { path: 'account', name: 'customer-account', component: blank },
          { path: 'account/sign-in', name: 'customer-sign-in', component: blank },
          { path: 'account/register', name: 'customer-register', component: blank }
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

describe('cart domain', () => {
  it('computes half-up line totals and keeps flagged lines out of the subtotal', () => {
    expect(lineTotal(12000, '0.500')).toBe(6000)
    expect(lineTotal(999, '0.5')).toBe(500)
    const current = view([line(), line({ product_id: 'p2', flag: 'unavailable', line_total: 5000 })])
    const shown = withOverlay(current, { p1: '1', p3: '2' }, { p3: card({ id: 'p3', price: 4000, unit: 'piece', step: '1' }) })
    expect(shown.lines.map((item) => [item.product_id, item.qty])).toEqual([['p1', '1'], ['p2', '2.000'], ['p3', '2']])
    expect(shown.subtotal).toBe(12000 + 8000)
    expect(shown.unavailable_count).toBe(1)
    expect(withOverlay(current, { p1: null }, {}).count).toBe(1)
  })

  it('keys the cart by guest or customer and gives staff no cart', () => {
    expect(cartOwner('unknown', null, null)).toBeNull()
    expect(cartOwner('signed_out', null, null)).toBe('guest')
    expect(cartOwner('signed_in', 'u1', ['customer'])).toBe('user:u1')
    expect(cartOwner('signed_in', 'u2', ['admin'])).toBeNull()
  })
})

describe('cart store', () => {
  it('updates the quantity at once and rolls back to the server value when the write fails', async () => {
    const server = backend(view([line()]))
    setActivePinia(createPinia())
    const cart = useCartStore()
    await cart.syncOwner('guest')
    server.failPut = 'cart.qty_too_large'
    const write = cart.setQty(line(), 3)
    expect(cart.line('p1')?.qty).toBe('3')
    expect(cart.pending('p1')).toBe(true)
    await write
    expect(cart.line('p1')?.qty).toBe('2.000')
    expect(cart.pending('p1')).toBe(false)
    expect(cart.errorCode).toBe('cart.qty_too_large')
  })

  it('coalesces writes queued for one product into the latest value', async () => {
    const server = backend(view([line()]))
    setActivePinia(createPinia())
    const cart = useCartStore()
    await cart.syncOwner('guest')
    const first = cart.setQty(line(), 2.5)
    const second = cart.setQty(line(), 3)
    await Promise.all([first, second])
    expect(server.puts.map((put) => put.qty)).toEqual(['3'])
    expect(cart.line('p1')?.qty).toBe('3.000')
  })
})

describe('steppers and add buttons', () => {
  it('adds one step of a weighed product and steps by 0,5 kg on the product page', async () => {
    const server = backend()
    const { wrapper } = await mountAt('/p/p1')
    await wrapper.get('[data-test="add-to-cart"]').trigger('click')
    await flushPromises()
    expect(server.puts).toEqual([{ id: 'p1', qty: '0.5' }])
    expect(wrapper.get('[data-test="cart-stepper"] output').text()).toBe('0,5 kg')
    await wrapper.get('[data-test="increase"]').trigger('click')
    await flushPromises()
    expect(server.puts.at(-1)).toEqual({ id: 'p1', qty: '1' })
    expect(wrapper.get('[data-test="cart-stepper"] output').text()).toBe('1 kg')
  })

  it('turns a card add button into a stepper and offers no add for out-of-stock cards', async () => {
    backend()
    const { wrapper } = await mountAt('/c/c1')
    const cards = wrapper.findAll('[data-test="product-card"]')
    expect(cards[1]?.find('[data-test="add-to-cart"]').exists()).toBe(false)
    await cards[0]?.get('[data-test="add-to-cart"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="product-card"]')[0]?.find('[data-test="cart-stepper"]').exists()).toBe(true)
  })

  it('shows the translated error and the server quantity after a refused change', async () => {
    const server = backend(view([line()]))
    const { wrapper } = await mountAt('/cart')
    server.failPut = 'cart.too_many_writes'
    await wrapper.get('[data-test="increase"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="cart-error"]').text()).toBe('Juda tez. Bir daqiqadan soʻng qayta urinib koʻring.')
    expect(wrapper.get('[data-test="cart-stepper"] output').text()).toBe('2 kg')
  })

  it('hides cart controls from staff accounts and never calls the cart', async () => {
    const server = backend()
    server.me = () => json({ ...customer, id: 'u9', roles: ['admin'] })
    const { wrapper } = await mountAt('/p/p1')
    expect(wrapper.find('[data-test="add-to-cart"]').exists()).toBe(false)
    expect(server.cartGets).toBe(0)
  })
})

describe('cart bar', () => {
  it('shows count and subtotal on browse pages and hides when empty or on the cart page', async () => {
    backend(view([line(), line({ product_id: 'p2', name_uz: 'Patir non', unit: 'piece', step: '1', price: 4000, qty: '4.000', line_total: 16000 })]))
    const { wrapper, router } = await mountAt('/')
    expect(wrapper.get('[data-test="cart-bar-count"]').text()).toBe('Savat · 2 ta')
    expect(wrapper.get('[data-test="cart-bar-total"]').text()).toBe('40 000 soʻm')
    await router.push('/cart')
    await flushPromises()
    expect(wrapper.find('[data-test="cart-bar"]').exists()).toBe(false)
  })

  it('stays hidden when the cart is empty', async () => {
    backend()
    const { wrapper } = await mountAt('/')
    expect(wrapper.find('[data-test="cart-bar"]').exists()).toBe(false)
  })

  it('uses the Telegram MainButton instead of the in-page bar and releases it on leaving', async () => {
    backend(view([line()]))
    const main = { setText: vi.fn(), show: vi.fn(), hide: vi.fn(), enable: vi.fn(), disable: vi.fn(), onClick: vi.fn(), offClick: vi.fn() }
    fakeWebApp({ MainButton: main })
    const { wrapper, router } = await mountAt('/')
    await flushPromises()
    expect(wrapper.find('[data-test="cart-bar"]').exists()).toBe(false)
    expect(main.setText).toHaveBeenLastCalledWith('Savat · 1 ta · 24 000 soʻm')
    expect(main.show).toHaveBeenCalled()
    const handler = main.onClick.mock.calls[0]?.[0] as () => void
    handler()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('customer-cart')
    expect(main.offClick).toHaveBeenCalledWith(handler)
    expect(main.setText).toHaveBeenLastCalledWith('Telefon raqamni kiritish')
    expect(main.enable).toHaveBeenCalled()
    wrapper.unmount()
    expect(main.hide).toHaveBeenCalled()
  })
})

describe('cart page', () => {
  it('lists lines with price per unit, total and stepper, flags unavailable lines and keeps checkout disabled', async () => {
    backend(view([line(), line({ product_id: 'p2', name_uz: 'Shakar', price: 13000, qty: '1.000', line_total: 13000, availability: 'out', flag: 'unavailable' })]))
    const { wrapper } = await mountAt('/cart')
    expect(wrapper.get('[data-test="cart-title"]').text()).toBe('Savat')
    const rows = wrapper.findAll('[data-test="cart-line"]')
    expect(rows[0]?.get('[data-test="cart-line-price"]').text()).toBe('12 000 soʻm / kg')
    expect(rows[0]?.get('[data-test="cart-line-total"]').text()).toBe('24 000 soʻm')
    expect(rows[0]?.find('[data-test="cart-stepper"]').exists()).toBe(true)
    expect(rows[1]?.get('[data-test="cart-line-flag"]').text()).toBe('Tugagan')
    expect(rows[1]?.find('[data-test="cart-stepper"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="cart-subtotal"]').text()).toContain('24 000 soʻm')
    expect(wrapper.get('[data-test="checkout"]').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).not.toMatch(/on_hand|qoldi: \d/)
    await rows[1]?.get('[data-test="cart-line-remove"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="cart-line"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="cart-line-flag"]').exists()).toBe(false)
  })

  it('clears the whole cart only after the customer confirms', async () => {
    const state = backend(view([line(), line({ product_id: 'p2', name_uz: 'Shakar' })]))
    const { wrapper } = await mountAt('/cart')
    expect(wrapper.get('[data-test="cart-clear"]').attributes('aria-label')).toBe('Savatni tozalash')
    await wrapper.get('[data-test="cart-clear"]').trigger('click')
    expect(wrapper.get('[data-test="cart-clear-ask"]').text()).toContain('olib tashlansinmi')
    await wrapper.get('[data-test="cart-clear-no"]').trigger('click')
    expect(wrapper.find('[data-test="cart-clear-ask"]').exists()).toBe(false)
    expect(state.cart.lines).toHaveLength(2)
    await wrapper.get('[data-test="cart-clear"]').trigger('click')
    await wrapper.get('[data-test="cart-clear-yes"]').trigger('click')
    await flushPromises()
    expect(state.cart.lines).toHaveLength(0)
    expect(wrapper.find('[data-test="cart-empty"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="cart-clear"]').exists()).toBe(false)
  })

  it('tells a guest to enter a phone number first and takes them there, then back to the cart', async () => {
    backend(view([line()]))
    const { wrapper, router } = await mountAt('/cart')
    expect(wrapper.get('[data-test="cart-step-hint"]').text()).toContain('avval telefon raqamingizni kiriting')
    const button = wrapper.get('[data-test="checkout"]')
    expect(button.text()).toContain('Telefon raqamni kiritish')
    expect(button.attributes('disabled')).toBeUndefined()
    await button.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/account/register?next=/cart')
  })

  it('keeps the button off and says why when a sold-out item is in the cart', async () => {
    backend(view([line(), line({ product_id: 'p2', availability: 'out', flag: 'unavailable' })]))
    const { wrapper } = await mountAt('/cart')
    expect(wrapper.get('[data-test="cart-step-hint"]').text()).toContain('tugagan mahsulotlarni')
    expect(wrapper.get('[data-test="checkout"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-test="checkout"]').text()).toContain('Davom etish')
  })

  it('shows the empty state with a way back to shopping', async () => {
    backend()
    const { wrapper } = await mountAt('/cart')
    expect(wrapper.get('[data-test="cart-empty"]').text()).toContain('Savat boʻsh.')
    expect(wrapper.get('[data-test="cart-empty"]').text()).toContain('Xarid qilish')
    expect(wrapper.find('[data-test="checkout"]').exists()).toBe(false)
  })

  it('refetches the merged cart after the guest signs in', async () => {
    const server = backend(view([line()]))
    const { wrapper } = await mountAt('/cart')
    const before = server.cartGets
    server.cart = view([line({ qty: '3.000', line_total: 36000 })])
    await useSessionStore().loginCustomer({ phone: '901234567', password: 'secret123' })
    await flushPromises()
    expect(server.cartGets).toBe(before + 1)
    expect(wrapper.get('[data-test="cart-stepper"] output').text()).toBe('3 kg')
  })
})

interface HeldCall {
  kind: 'get' | 'put' | 'delete'
  id: string | null
  qty: string | null
  asCustomer: boolean
  resolve: (value: CartView) => void
}

function heldClient(initial: CartView = view([])) {
  const calls: HeldCall[] = []
  const hold = (kind: HeldCall['kind'], id: string | null, qty: string | null, asCustomer: boolean) =>
    new Promise<CartView>((resolve) => calls.push({ kind, id, qty, asCustomer, resolve }))
  const client: CartApi = {
    get: (asCustomer = false) => (calls.length === 0 && !asCustomer ? Promise.resolve(initial) : hold('get', null, null, asCustomer)),
    setQty: (id: string, qty: string, asCustomer = false) => hold('put', id, qty, asCustomer),
    remove: (id: string, asCustomer = false) => hold('delete', id, null, asCustomer),
    clear: (asCustomer = false) => hold('delete', null, null, asCustomer)
  }
  return { client, calls }
}

describe('cart write queue', () => {
  it('serialises writes across products so the first two guest adds both persist', async () => {
    setActivePinia(createPinia())
    const cart = useCartStore()
    const { client, calls } = heldClient()
    await cart.syncOwner('guest', client)
    void cart.setQty(card(), '0.5', client)
    void cart.setQty(card({ id: 'p2', name_uz: 'Piyoz' }), '0.5', client)
    await flushPromises()
    expect(calls).toHaveLength(1)
    calls[0]?.resolve(view([line({ qty: '0.500', line_total: 6000 })]))
    await flushPromises()
    expect(calls).toHaveLength(2)
    expect(cart.view.lines.map((item) => item.product_id)).toEqual(['p1', 'p2'])
    calls[1]?.resolve(view([line({ qty: '0.500', line_total: 6000 }), line({ product_id: 'p2', qty: '0.500', line_total: 6000 })]))
    await cart.idle()
    expect(cart.view.lines.map((item) => [item.product_id, item.qty])).toEqual([['p1', '0.500'], ['p2', '0.500']])
  })

  it('keeps the newer quantity on screen when an older response arrives', async () => {
    setActivePinia(createPinia())
    const cart = useCartStore()
    const { client, calls } = heldClient(view([line()]))
    await cart.syncOwner('guest', client)
    void cart.setQty(line(), '2.5', client)
    await flushPromises()
    void cart.setQty(line(), '3', client)
    calls[0]?.resolve(view([line({ qty: '2.500' })]))
    await flushPromises()
    expect(cart.line('p1')?.qty).toBe('3')
    expect(calls[1]?.qty).toBe('3')
    calls[1]?.resolve(view([line({ qty: '3.000' })]))
    await cart.idle()
    expect(cart.line('p1')?.qty).toBe('3.000')
  })

  it('sends only the latest value while "+" is held', async () => {
    setActivePinia(createPinia())
    const cart = useCartStore()
    const { client, calls } = heldClient(view([line()]))
    await cart.syncOwner('guest', client)
    for (const qty of ['2.5', '3', '3.5', '4', '4.5']) {
      void cart.setQty(line(), qty, client)
      await flushPromises()
    }
    expect(calls.map((call) => call.qty)).toEqual(['2.5'])
    calls[0]?.resolve(view([line({ qty: '2.500' })]))
    await flushPromises()
    expect(calls.map((call) => call.qty)).toEqual(['2.5', '4.5'])
    expect(cart.line('p1')?.qty).toBe('4.5')
    calls[1]?.resolve(view([line({ qty: '4.500' })]))
    await cart.idle()
  })

  it('waits for a queued guest write before switching to the customer cart', async () => {
    setActivePinia(createPinia())
    const cart = useCartStore()
    const { client, calls } = heldClient()
    await cart.syncOwner('guest', client)
    void cart.setQty(card(), '0.5', client)
    const switching = cart.syncOwner('user:u1', client)
    await flushPromises()
    expect(calls.map((call) => [call.kind, call.asCustomer])).toEqual([['put', false]])
    calls[0]?.resolve(view([line({ qty: '0.500' })]))
    await flushPromises()
    expect(calls.map((call) => [call.kind, call.asCustomer])).toEqual([['put', false], ['get', true]])
    calls[1]?.resolve(view([line({ qty: '1.500' })]))
    await switching
    expect(cart.owner).toBe('user:u1')
    expect(cart.line('p1')?.qty).toBe('1.500')
  })
})

describe('customer session expiry', () => {
  it('sends the customer owner header, refreshes on session_expired and keeps the customer cart', async () => {
    const cartHeaders: (string | null)[] = []
    let cartCalls = 0
    const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/api/auth/refresh') return json(customer)
      if (url === '/api/cart') {
        cartCalls += 1
        cartHeaders.push(new Headers(init?.headers).get('X-Cart-Owner'))
        if (cartCalls === 1) return json({ code: 'auth.session_expired', message: 'x', fields: null }, 401)
        return json(view([line({ qty: '3.000' })]))
      }
      return json({ code: 'not_found', message: 'x', fields: null }, 404)
    })
    setActivePinia(createPinia())
    const cart = useCartStore()
    await cart.syncOwner('user:u1', cartApi(createApiClient(fetchFn)))
    expect(cartHeaders).toEqual(['customer', 'customer'])
    expect(fetchFn.mock.calls.map((call) => call[0])).toEqual(['/api/cart', '/api/auth/refresh', '/api/cart'])
    expect(cart.state).toBe('ready')
    expect(cart.line('p1')?.qty).toBe('3.000')
  })

  it('sends no owner header for a guest', async () => {
    const seen: (string | null)[] = []
    const fetchFn = vi.fn(async (_url: string, init?: RequestInit) => {
      seen.push(new Headers(init?.headers).get('X-Cart-Owner'))
      return json(view([]))
    })
    setActivePinia(createPinia())
    await useCartStore().syncOwner('guest', cartApi(createApiClient(fetchFn)))
    expect(seen).toEqual([null])
  })
})

describe('cart review fixes on pages', () => {
  it('keeps the Telegram MainButton with the cart text and handler after home, cart, home', async () => {
    backend(view([line()]))
    const main = { setText: vi.fn(), show: vi.fn(), hide: vi.fn(), enable: vi.fn(), disable: vi.fn(), onClick: vi.fn(), offClick: vi.fn() }
    fakeWebApp({ MainButton: main })
    const { wrapper, router } = await mountAt('/')
    await router.push('/cart')
    await flushPromises()
    await router.push('/')
    await flushPromises()
    expect(main.setText).toHaveBeenLastCalledWith('Savat · 1 ta · 24 000 soʻm')
    expect(main.show.mock.invocationCallOrder.at(-1) ?? 0).toBeGreaterThan(main.hide.mock.invocationCallOrder.at(-1) ?? 0)
    const handler = main.onClick.mock.calls.at(-1)?.[0] as () => void
    handler()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('customer-cart')
    wrapper.unmount()
  })

  it('stops the stepper at the line max_qty', async () => {
    backend(view([line({ qty: '100.000', max_qty: '100.000', line_total: 1200000 })]))
    const { wrapper } = await mountAt('/cart')
    expect(wrapper.get('[data-test="increase"]').attributes('disabled')).toBeDefined()
  })

  it('uses the compact named add button and a named stepper on category cards', async () => {
    backend()
    const { wrapper } = await mountAt('/c/c1')
    const add = wrapper.findAll('[data-test="product-card"]')[0]?.get('[data-test="add-to-cart"]')
    expect(add?.attributes('aria-label')).toBe('Kartoshka qoʻshish')
    expect(add?.classes()).toContain('app-button--icon')
    await add?.trigger('click')
    await flushPromises()
    const stepper = wrapper.findAll('[data-test="product-card"]')[0]?.get('[data-test="cart-stepper"]')
    expect(stepper?.attributes('aria-label')).toBe('Kartoshka miqdori')
    expect(stepper?.classes()).toContain('qty-stepper--compact')
  })

  it('pads browse pages under the floating bar and counts lines in Russian', async () => {
    backend(view([line()]))
    localStorage.setItem('yetkaz.locale.customer', 'ru')
    const { wrapper } = await mountAt('/')
    expect(wrapper.find('[data-test="cart-bar-spacer"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="cart-bar-count"]').text()).toBe('Корзина · 1 поз.')
  })

  it('pluralises the English cart count', () => {
    const i18n = createI18n({ legacy: false, locale: 'en', fallbackLocale, messages })
    expect(i18n.global.t('cart.bar', { n: 1 }, 1)).toBe('Cart · 1 item')
    expect(i18n.global.t('cart.bar', { n: 3 }, 3)).toBe('Cart · 3 items')
  })
})
