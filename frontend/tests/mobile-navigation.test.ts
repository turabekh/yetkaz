// @vitest-environment happy-dom
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import CustomerTabBar from '../src/ui/customer/CustomerTabBar.vue'
import { messages } from '../src/core/i18n'
import { useSessionStore } from '../src/core/stores/session'

const blank = { template: '<div />' }

async function mountTabs(path: string, roles: string[] | null, locale: 'uz' | 'ru' = 'uz') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  if (roles) {
    session.status = 'signed_in'
    session.me = { id: 'u1', store_id: 's1', username: 'ali', roles, locale: 'uz' } as never
  } else {
    session.status = 'signed_out'
  }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: blank },
      { path: '/search', name: 'customer-search', component: blank },
      { path: '/cart', name: 'customer-cart', component: blank },
      { path: '/orders', name: 'customer-orders', component: blank },
      { path: '/account', name: 'customer-account', component: blank },
      { path: '/account/sign-in', name: 'customer-sign-in', component: blank }
    ]
  })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(CustomerTabBar, {
    global: { plugins: [pinia, createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}], router], stubs: { 'q-icon': true } }
  })
  await flushPromises()
  return wrapper
}

function hrefs(wrapper: Awaited<ReturnType<typeof mountTabs>>): Record<string, string | undefined> {
  return Object.fromEntries(wrapper.findAll('.tab-bar__tab').map((tab) => [tab.attributes('data-test') ?? '', tab.attributes('href')]))
}

describe('customer tab bar', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('offers five labelled destinations in Uzbek and sends a visitor to sign in for orders and profile', async () => {
    const wrapper = await mountTabs('/', null)
    expect(wrapper.findAll('.tab-bar__label').map((label) => label.text())).toEqual(['Bosh sahifa', 'Qidirish', 'Savat', 'Buyurtmalar', 'Kirish'])
    expect(hrefs(wrapper)).toEqual({ 'tab-home': '/', 'tab-search': '/search', 'tab-cart': '/cart', 'tab-orders': '/account/sign-in', 'tab-profile': '/account/sign-in' })
  })

  it('opens orders and the profile directly for a signed-in customer, in Russian', async () => {
    const wrapper = await mountTabs('/', ['customer'], 'ru')
    expect(wrapper.findAll('.tab-bar__label').map((label) => label.text())).toEqual(['Главная', 'Поиск', 'Корзина', 'Заказы', 'Профиль'])
    expect(hrefs(wrapper)).toMatchObject({ 'tab-orders': '/orders', 'tab-profile': '/account' })
  })

  it('marks only the tab of the current page', async () => {
    const wrapper = await mountTabs('/search', null)
    const current = wrapper.findAll('[aria-current="page"]')
    expect(current).toHaveLength(1)
    expect(current[0]?.attributes('data-test')).toBe('tab-search')
  })

  it('shows the bar on the cart above its action bar and keeps it off the checkout and address form', () => {
    const source = readFileSync(resolve(process.cwd(), 'src/ui/customer/CustomerLayout.vue'), 'utf8')
    const routes = /const tabBarRoutes = new Set\(\[(.*?)\]\)/.exec(source)?.[1] ?? ''
    expect(routes).toContain("'customer-home'")
    expect(routes).toContain("'customer-order'")
    for (const name of ['customer-cart', 'customer-addresses']) expect(routes).toContain(`'${name}'`)
    for (const name of ['customer-checkout', 'customer-address-new']) expect(routes).not.toContain(`'${name}'`)
    const cart = readFileSync(resolve(process.cwd(), 'src/ui/customer/cart/CartPage.vue'), 'utf8')
    expect(cart).toContain('.cart__bar { position: fixed; left: 0; right: 0; bottom: var(--bottom-nav-offset, 0px);')
  })
})

describe('stacked data table', () => {
  it('labels every cell with its column so rows read as cards on a phone', async () => {
    const { default: DataTable } = await import('../src/ui/base/DataTable.vue')
    const wrapper = mount(DataTable, {
      props: { stacked: true, columns: [{ key: 'number', label: 'Number' }, { key: 'total', label: 'Total', numeric: true }], rows: [{ id: 'a' }] },
      slots: { 'cell-number': 'N1', 'cell-total': '5 000' }
    })
    expect(wrapper.find('[data-test="data-table"]').classes()).toContain('data-table--stacked')
    expect(wrapper.findAll('td').map((cell) => cell.attributes('data-label'))).toEqual(['Number', 'Total'])
    await wrapper.setProps({ stacked: false })
    expect(wrapper.find('[data-test="data-table"]').classes()).not.toContain('data-table--stacked')
  })
})
