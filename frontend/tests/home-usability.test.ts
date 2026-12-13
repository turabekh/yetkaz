// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar, QIcon } from 'quasar'
import { createMemoryHistory, createRouter } from 'vue-router'
import HomePage from '../src/ui/customer/HomePage.vue'
import { fallbackLocale, messages } from '../src/core/i18n'
import { outlinedIcon } from '../src/core/icons'
import { useSessionStore } from '../src/core/stores/session'
import type { Me } from '../src/core/api/types'

const blank = { template: '<div />' }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

async function mountHome(status: 'signed_out' | 'signed_in') {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/catalog/home') return json({ store: { name: 'Ali market' }, categories: [] })
    return json({ items: [] })
  }))
  const pinia = createPinia()
  setActivePinia(pinia)
  const session = useSessionStore()
  if (status === 'signed_in') session.$patch({ status: 'signed_in', me: { id: 'c1', username: 'c', full_name: 'Ali', roles: ['customer'] } as unknown as Me })
  else session.$patch({ status: 'signed_out', me: null })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: 'customer-home', component: HomePage },
      { path: '/account/sign-in', name: 'customer-sign-in', component: blank },
      { path: '/account/register', name: 'customer-register', component: blank },
      { path: '/:rest(.*)*', component: blank }
    ]
  })
  await router.push('/')
  const wrapper = mount({ template: '<router-view />' }, {
    global: {
      plugins: [pinia, createI18n({ legacy: false, locale: 'uz', fallbackLocale, messages }), [Quasar, {}], router],
      stubs: { 'q-icon': true, 'q-spinner': true, HomeVoice: true, BuyAgainRow: true }
    }
  })
  await flushPromises()
  return wrapper
}

afterEach(() => vi.unstubAllGlobals())

describe('icon names', () => {
  it('draws plain names with the outlined font that is loaded', () => {
    expect(outlinedIcon('login')).toEqual({ cls: 'material-icons-outlined', content: 'login' })
    expect(outlinedIcon('account_circle')).toEqual({ cls: 'material-icons-outlined', content: 'account_circle' })
  })

  it('leaves prefixed and image names to Quasar', () => {
    expect(outlinedIcon('o_login')).toBeUndefined()
    expect(outlinedIcon('sym_o_home')).toBeUndefined()
    expect(outlinedIcon('img:/logo.png')).toBeUndefined()
    expect(outlinedIcon('svguse:/icons.svg#cart')).toBeUndefined()
    expect(outlinedIcon('fas fa-cart')).toBeUndefined()
  })

  it('renders a plain name as an outlined ligature, not as the class of a missing font', () => {
    const wrapper = mount(QIcon, {
      props: { name: 'login' },
      global: { plugins: [[Quasar, {}]] },
      attachTo: document.body
    })
    wrapper.vm.$q.iconMapFn = outlinedIcon
    return wrapper.vm.$nextTick().then(() => {
      expect(wrapper.classes()).toContain('material-icons-outlined')
      expect(wrapper.text()).toBe('login')
    })
  })
})

describe('home page sign-in and register', () => {
  it('offers sign in and register to a signed-out visitor', async () => {
    const wrapper = await mountHome('signed_out')
    const join = wrapper.find('[data-test="home-join"]')
    expect(join.exists()).toBe(true)
    expect(join.text()).toContain(messages.uz.catalog.joinTitle)
    expect(wrapper.find('[data-test="home-sign-in"]').attributes('href')).toBe('/account/sign-in')
    expect(wrapper.find('[data-test="home-register"]').attributes('href')).toBe('/account/register')
    expect(wrapper.find('[data-test="home-register"]').text()).toBe(messages.uz.account.register)
  })

  it('hides the card once the customer is signed in', async () => {
    const wrapper = await mountHome('signed_in')
    expect(wrapper.find('[data-test="home-join"]').exists()).toBe(false)
  })
})
