// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import CategoriesPage from '../src/ui/admin/CategoriesPage.vue'
import { messages } from '../src/core/i18n'
import type { Category } from '../src/core/api/categories'
import { adminNav, visibleNav } from '../src/core/domain/adminNav'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function cat(id: string, parent_id: string | null, sort: number, product_count = 0): Category {
  return { id, parent_id, name_uz: `${id}-uz`, name_ru: `${id}-ru`, sort, product_count }
}

const items = [cat('food', null, 0, 4), cat('bread', 'food', 0), cat('milk', 'food', 1), cat('drinks', null, 1)]

type Handler = (url: string, init?: RequestInit) => Response

function stubApi(handler: Handler = () => json({}, 500), list: Category[] = items) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/admin/categories' && (!init?.method || init.method === 'GET')) return json({ items: list })
    return handler(url, init)
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

async function mountPage(locale = 'en') {
  const pinia = createPinia()
  setActivePinia(pinia)
  const wrapper = mount(CategoriesPage, {
    attachTo: document.body,
    global: {
      plugins: [pinia, createI18n({ legacy: false, locale, fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

type Wrapper = Awaited<ReturnType<typeof mountPage>>

function row(wrapper: Wrapper, id: string) {
  return wrapper.find(`[data-test="category-row-${id}"]`)
}

function callOf(fetchFn: ReturnType<typeof stubApi>, url: string, method: string) {
  const call = fetchFn.mock.calls.find(([u, init]) => u === url && init?.method === method)
  return call ? { body: call[1]?.body ? JSON.parse(String(call[1].body)) : undefined } : undefined
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('categories page', () => {
  it('is in the admin nav for owner and admin only', () => {
    expect(visibleNav(['admin'], adminNav).map((i) => i.to)).toContain('/admin/categories')
    expect(visibleNav(['picker'], adminNav).map((i) => i.to)).not.toContain('/admin/categories')
  })

  it('renders the tree indented with product counts', async () => {
    stubApi()
    const wrapper = await mountPage()
    const ids = wrapper.findAll('[data-test^="category-row-"]').map((r) => r.attributes('data-test'))
    expect(ids).toEqual(['category-row-food', 'category-row-bread', 'category-row-milk', 'category-row-drinks'])
    expect(row(wrapper, 'bread').attributes('data-depth')).toBe('1')
    expect(row(wrapper, 'bread').classes()).toContain('category-row--depth-1')
    expect(row(wrapper, 'food').find('[data-test="category-name"]').text()).toBe('food-uz')
    expect(row(wrapper, 'food').find('[data-test="category-count"]').text()).toBe('Products: 4')
  })

  it('shows the empty state and the error state', async () => {
    stubApi(undefined, [])
    expect((await mountPage()).find('[data-test="category-empty"]').exists()).toBe(true)
    vi.stubGlobal('fetch', vi.fn(async () => json({ code: 'internal', message: 'x' }, 500)))
    const failed = await mountPage()
    expect(failed.find('[data-test="category-error"]').text()).toContain(messages.en.errors.internal)
  })

  it('adds a category under a parent', async () => {
    const fetchFn = stubApi(() => json(cat('cheese', 'food', 2), 201))
    const wrapper = await mountPage()
    await wrapper.find('[data-test="category-add"] button, button[data-test="category-add"]').trigger('click')
    await wrapper.find('[data-test="category-name-uz"]').setValue(' Pishloq ')
    await wrapper.find('[data-test="category-name-ru"]').setValue('Сыр')
    await wrapper.find('[data-test="category-parent"]').setValue('food')
    await wrapper.find('[data-test="category-panel"]').trigger('submit')
    await flushPromises()
    expect(callOf(fetchFn, '/api/admin/categories', 'POST')?.body).toEqual({ name_uz: 'Pishloq', name_ru: 'Сыр', parent_id: 'food' })
    expect(wrapper.find('[data-test="category-panel"]').exists()).toBe(false)
  })

  it('renames a category', async () => {
    const fetchFn = stubApi(() => json(cat('food', null, 0)))
    const wrapper = await mountPage()
    await row(wrapper, 'food').find('[data-test="category-rename"]').trigger('click')
    expect((wrapper.find('[data-test="category-name-uz"]').element as HTMLInputElement).value).toBe('food-uz')
    await wrapper.find('[data-test="category-name-uz"]').setValue('Oziq-ovqat')
    await wrapper.find('[data-test="category-panel"]').trigger('submit')
    await flushPromises()
    expect(callOf(fetchFn, '/api/admin/categories/food', 'PATCH')?.body).toEqual({ name_uz: 'Oziq-ovqat', name_ru: 'food-ru' })
  })

  it('moves a category, offering only valid parents', async () => {
    const fetchFn = stubApi(() => json(cat('food', 'drinks', 0)))
    const wrapper = await mountPage()
    await row(wrapper, 'food').find('[data-test="category-move"]').trigger('click')
    const options = wrapper.findAll('[data-test^="category-parent-"]').map((o) => o.attributes('value'))
    expect(options).toEqual(['drinks'])
    await wrapper.find('[data-test="category-parent"]').setValue('drinks')
    await wrapper.find('[data-test="category-panel"]').trigger('submit')
    await flushPromises()
    expect(callOf(fetchFn, '/api/admin/categories/food/move', 'POST')?.body).toEqual({ parent_id: 'drinks' })
  })

  it('reorders siblings with the full sibling list', async () => {
    const fetchFn = stubApi(() => json({ items: [] }))
    const wrapper = await mountPage()
    expect(row(wrapper, 'bread').find('[data-test="category-up"]').attributes('disabled')).toBeDefined()
    await row(wrapper, 'bread').find('[data-test="category-down"]').trigger('click')
    await flushPromises()
    expect(callOf(fetchFn, '/api/admin/categories/order', 'PUT')?.body).toEqual({ parent_id: 'food', ids: ['milk', 'bread'] })
  })

  it('deletes after confirm', async () => {
    const fetchFn = stubApi(() => new Response(null, { status: 204 }))
    const wrapper = await mountPage()
    await row(wrapper, 'drinks').find('[data-test="category-delete"]').trigger('click')
    expect(callOf(fetchFn, '/api/admin/categories/drinks', 'DELETE')).toBeUndefined()
    expect(wrapper.find('[data-test="category-panel-title"]').text()).toBe('Delete drinks-uz?')
    await wrapper.find('[data-test="category-panel"]').trigger('submit')
    await flushPromises()
    expect(callOf(fetchFn, '/api/admin/categories/drinks', 'DELETE')).toBeDefined()
  })

  it('shows the translated error when deleting a category with products and keeps it', async () => {
    stubApi(() => json({ code: 'category.has_products', message: 'x', fields: null }, 409))
    const wrapper = await mountPage('uz')
    await row(wrapper, 'food').find('[data-test="category-delete"]').trigger('click')
    await wrapper.find('[data-test="category-panel"]').trigger('submit')
    await flushPromises()
    expect(wrapper.find('[data-test="category-action-error"]').text()).toBe(messages.uz.errors.category.has_products)
    expect(row(wrapper, 'food').exists()).toBe(true)
    expect(wrapper.find('[data-test="category-panel"]').exists()).toBe(true)
  })
})
