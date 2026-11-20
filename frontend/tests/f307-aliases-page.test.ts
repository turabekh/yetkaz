// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import AliasesPage from '../src/ui/admin/aliases/AliasesPage.vue'
import { messages } from '../src/core/i18n'
import { visibleNav } from '../src/core/domain/adminNav'
import type { AdminAlias } from '../src/core/api/aliases'

function json(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function alias(id: string, overrides: Partial<AdminAlias> = {}): AdminAlias {
  return {
    id,
    text: `kartoshka ${id}`,
    product_id: 'p1',
    product_name_uz: 'Kartoshka',
    product_name_ru: 'Картофель',
    source: 'learned',
    hits: 4,
    last_used_at: null,
    created_at: '2026-11-18T10:00:00Z',
    ...overrides
  }
}

type Handler = (url: string, init?: RequestInit) => Response

function stubFetch(handler: Handler) {
  const fetchFn = vi.fn(async (url: string, init?: RequestInit) => handler(url, init))
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

const listBody = { items: [alias('a1'), alias('a2', { source: 'manual', text: 'kartoshka', hits: 9 })], total: 2, page: 1, limit: 50 }

async function mountPage() {
  const wrapper = mount(AliasesPage, {
    attachTo: document.body,
    global: {
      plugins: [createPinia(), createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

afterEach(() => {
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

describe('admin aliases page', () => {
  it('lists aliases with product, source word, hits and last use', async () => {
    stubFetch(() => json(listBody))
    const wrapper = await mountPage()
    const rows = wrapper.findAll('[data-test="data-row"]')
    expect(rows).toHaveLength(2)
    const first = wrapper.get('[data-test="data-row"]:nth-child(1)')
    const second = wrapper.get('[data-test="data-row"]:nth-child(2)')
    expect(first.find('[data-test="alias-text"]').text()).toBe('kartoshka a1')
    expect(first.find('[data-test="alias-product"]').text()).toBe('Kartoshka')
    expect(first.find('[data-test="alias-source"]').text()).toContain('Learned')
    expect(second.find('[data-test="alias-source"]').text()).toContain('Manual')
    expect(second.find('[data-test="alias-hits"]').text()).toBe('9')
    expect(first.text()).toContain('Never')
    expect(first.find('[data-test="alias-promote"]').exists()).toBe(true)
    expect(second.find('[data-test="alias-promote"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="aliases-page-of"]').text()).toBe('Page 1 of 1')
  })

  it('shows the empty and error states', async () => {
    stubFetch(() => json({ items: [], total: 0, page: 1, limit: 50 }))
    const empty = await mountPage()
    expect(empty.find('[data-test="aliases-empty"]').exists()).toBe(true)
    empty.unmount()
    stubFetch(() => json({ code: 'auth.forbidden', message: 'no' }, 403))
    const failed = await mountPage()
    expect(failed.find('[data-test="aliases-error"]').exists()).toBe(true)
  })

  it('filters by source through the query', async () => {
    const fetchFn = stubFetch(() => json(listBody))
    const wrapper = await mountPage()
    await wrapper.find('[data-test="filter-source"]').setValue('learned')
    await flushPromises()
    const last = String(fetchFn.mock.calls.at(-1)?.[0])
    expect(last).toContain('/api/admin/aliases?source=learned&page=1&limit=50')
  })

  it('edits text inline and sends only the text', async () => {
    const fetchFn = stubFetch((url, init) => {
      if (init?.method === 'PATCH') return json({ id: 'a1', text: 'kartoshkalar', product_id: 'p1', source: 'learned', hits: 4 })
      return json(listBody)
    })
    const wrapper = await mountPage()
    await wrapper.get('[data-test="alias-edit"]').trigger('click')
    await wrapper.find('[data-test="edit-text"]').setValue('kartoshkalar')
    await wrapper.find('[data-test="edit-save"]').trigger('click')
    await flushPromises()
    const patch = fetchFn.mock.calls.find(([, init]) => init?.method === 'PATCH')
    expect(patch?.[0]).toBe('/api/admin/aliases/a1')
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ text: 'kartoshkalar' })
    expect(wrapper.find('[data-test="edit-text"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="alias-text"]').text()).toBe('kartoshkalar')
    expect(wrapper.find('[data-test="alias-row-result"]').text()).toBe('Saved.')
  })

  it('shows the mapped message when the edit is refused and keeps the input', async () => {
    stubFetch((url, init) => {
      if (init?.method === 'PATCH') return json({ code: 'alias.taken', message: 'taken' }, 409)
      return json(listBody)
    })
    const wrapper = await mountPage()
    await wrapper.get('[data-test="alias-edit"]').trigger('click')
    await wrapper.find('[data-test="edit-text"]').setValue('kartoshka')
    await wrapper.find('[data-test="edit-save"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="alias-row-error"]').text()).toBe('This product already has this alias.')
    expect((wrapper.find('[data-test="edit-text"]').element as HTMLInputElement).value).toBe('kartoshka')
  })

  it('changes the product through the picker', async () => {
    const fetchFn = stubFetch((url, init) => {
      if (url.startsWith('/api/admin/products')) return json({ items: [{ id: 'p2', name_uz: 'Piyoz', name_ru: 'Лук' }], total: 1, limit: 8, offset: 0 })
      if (init?.method === 'PATCH') return json({ id: 'a1', text: 'kartoshka a1', product_id: 'p2', source: 'learned', hits: 4 })
      return json(listBody)
    })
    const wrapper = await mountPage()
    await wrapper.get('[data-test="alias-edit"]').trigger('click')
    const row = wrapper.get('[data-test="data-row"]')
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    await row.find('[data-test="product-picker-input"]').setValue('p')
    await row.find('[data-test="product-picker-input"]').setValue('piy')
    vi.advanceTimersByTime(249)
    expect(fetchFn.mock.calls.some(([url]) => String(url).includes('products'))).toBe(false)
    vi.advanceTimersByTime(1)
    vi.useRealTimers()
    await flushPromises()
    expect(fetchFn.mock.calls.filter(([url]) => String(url).includes('products'))).toHaveLength(1)
    await row.find('[data-test="product-picker-option"]').trigger('click')
    expect(row.find('[data-test="edit-product"]').text()).toBe('Piyoz')
    await row.find('[data-test="edit-save"]').trigger('click')
    await flushPromises()
    const patch = fetchFn.mock.calls.find(([, init]) => init?.method === 'PATCH')
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ product_id: 'p2' })
    expect(wrapper.get('[data-test="alias-product"]').text()).toBe('Piyoz')
  })

  it('promotes a learned alias and shows it as manual', async () => {
    stubFetch((url, init) => {
      if (init?.method === 'PATCH') return json({ id: 'a1', text: 'kartoshka a1', product_id: 'p1', source: 'manual', hits: 4 })
      return json(listBody)
    })
    const wrapper = await mountPage()
    await wrapper.get('[data-test="alias-promote"]').trigger('click')
    await flushPromises()
    const row = wrapper.get('[data-test="data-row"]')
    expect(row.find('[data-test="alias-source"]').text()).toContain('Manual')
    expect(row.find('[data-test="alias-promote"]').exists()).toBe(false)
  })

  it('deletes only after confirm and reloads the list when the alias is already gone', async () => {
    let fail = true
    const fetchFn = stubFetch((url, init) => {
      if (init?.method === 'DELETE') return fail ? json({ code: 'alias.not_found', message: 'gone' }, 404) : json(null, 204)
      return json(listBody)
    })
    const wrapper = await mountPage()
    await wrapper.get('[data-test="alias-delete"]').trigger('click')
    expect(fetchFn.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false)
    expect(wrapper.find('[data-test="delete-confirm"]').text()).toBe('Delete «kartoshka a1»?')
    const lists = () => fetchFn.mock.calls.filter(([, init]) => !init?.method || init.method === 'GET').length
    const before = lists()
    await wrapper.find('[data-test="delete-yes"]').trigger('click')
    await flushPromises()
    expect(lists()).toBe(before + 1)
    expect(wrapper.findAll('[data-test="data-row"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="alias-notice"]').text()).toBe('Alias not found. The list was refreshed.')
    fail = false
    await wrapper.get('[data-test="alias-delete"]').trigger('click')
    await wrapper.find('[data-test="delete-yes"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test="data-row"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="alias-deleted"]').text()).toBe('Alias deleted.')
  })

  it('cancelling the confirm sends nothing', async () => {
    const fetchFn = stubFetch(() => json(listBody))
    const wrapper = await mountPage()
    await wrapper.get('[data-test="alias-delete"]').trigger('click')
    await wrapper.find('[data-test="delete-no"]').trigger('click')
    expect(wrapper.find('[data-test="delete-confirm"]').exists()).toBe(false)
    expect(fetchFn.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false)
  })

  it('appears in the admin nav for owner and admin only', () => {
    expect(visibleNav(['owner']).some((item) => item.to === '/admin/aliases')).toBe(true)
    expect(visibleNav(['operator']).some((item) => item.to === '/admin/aliases')).toBe(false)
  })
})
