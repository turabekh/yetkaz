// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { Quasar } from 'quasar'
import AuditPage from '../src/ui/admin/AuditPage.vue'
import { messages } from '../src/core/i18n'
import type { AuditEntry } from '../src/core/api/types'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function entry(id: string, overrides: Partial<AuditEntry> = {}): AuditEntry {
  return {
    id,
    created_at: '2026-11-18T05:06:07Z',
    actor_id: 'u1',
    actor_username: 'ali',
    impersonator_id: null,
    impersonator_username: null,
    action: 'auth.login',
    entity: 'user',
    entity_id: 'u1',
    before: { username: 'ali', roles: ['admin'] },
    after: { username: 'ali', roles: ['owner'] },
    ip: null,
    ...overrides
  }
}

const facets = { actions: ['auth.login', 'auth.logout'], entities: ['user'], actors: [{ id: 'u1', username: 'ali' }] }

function stubApi(pages: Record<string, unknown>[]) {
  const queue = [...pages]
  const fetchFn = vi.fn(async (url: string) => {
    if (url.startsWith('/api/admin/audit/facets')) return json(facets)
    const next = queue.shift()
    return next && 'code' in next ? json(next, 422) : json(next ?? { items: [], next_cursor: null })
  })
  vi.stubGlobal('fetch', fetchFn)
  return fetchFn
}

function listCalls(fetchFn: ReturnType<typeof stubApi>): URLSearchParams[] {
  return fetchFn.mock.calls
    .map(([url]) => url)
    .filter((url) => url.startsWith('/api/admin/audit?'))
    .map((url) => new URLSearchParams(url.split('?')[1]))
}

async function mountPage() {
  const wrapper = mount(AuditPage, {
    attachTo: document.body,
    global: {
      plugins: [createPinia(), createI18n({ legacy: false, locale: 'en', fallbackLocale: 'ru', messages }), [Quasar, {}]],
      stubs: { 'q-icon': true, 'q-spinner': true, 'q-page': { template: '<div><slot /></div>' } }
    }
  })
  await flushPromises()
  return wrapper
}

describe('audit page', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('renders rows with a derived summary and fills filters from facets', async () => {
    stubApi([{ items: [entry('e1')], next_cursor: null }])
    const wrapper = await mountPage()

    const rows = wrapper.findAll('[data-test="data-row"]')
    expect(rows).toHaveLength(1)
    expect(rows[0]?.text()).toContain('ali signed in')
    expect(rows[0]?.text()).toContain('auth.login')
    expect(wrapper.findAll('[data-test="filter-action"] option').map((o) => o.text())).toEqual(['Any', 'auth.login', 'auth.logout'])
  })

  it('sends the chosen filters on apply', async () => {
    const fetchFn = stubApi([{ items: [], next_cursor: null }, { items: [], next_cursor: null }])
    const wrapper = await mountPage()

    await wrapper.get('[data-test="filter-actor"]').setValue('u1')
    await wrapper.get('[data-test="filter-action"]').setValue('auth.login')
    await wrapper.get('[data-test="filter-entity"]').setValue('user')
    await wrapper.get('[data-test="filter-date-from"]').setValue('2026-11-01')
    await wrapper.get('[data-test="filter-date-to"]').setValue('2026-11-18')
    await wrapper.get('[data-test="audit-filters"]').trigger('submit')
    await flushPromises()

    const last = listCalls(fetchFn).at(-1)
    expect(Object.fromEntries(last ?? [])).toEqual({
      actor_id: 'u1',
      action: 'auth.login',
      entity: 'user',
      date_from: '2026-11-01',
      date_to: '2026-11-18',
      limit: '50'
    })
    expect(wrapper.find('[data-test="audit-empty"]').exists()).toBe(true)
  })

  it('opens a diff that marks the changed key', async () => {
    stubApi([{ items: [entry('e1')], next_cursor: null }])
    const wrapper = await mountPage()

    await wrapper.get('[data-test="data-row"]').trigger('click')

    const changed = wrapper.findAll('[data-test="diff-row"][data-kind="changed"]')
    expect(changed.map((row) => row.attributes('data-path'))).toEqual(['roles'])
    expect(changed[0]?.text()).toContain('Changed')
    expect(wrapper.get('[data-test="diff-row"][data-path="username"]').attributes('data-kind')).toBe('unchanged')

    await wrapper.get('[data-test="diff-close"]').trigger('click')
    expect(wrapper.find('[data-test="audit-diff"]').exists()).toBe(false)
  })

  it('appends the next page with the cursor', async () => {
    const fetchFn = stubApi([
      { items: [entry('e1')], next_cursor: 'c1' },
      { items: [entry('e2', { action: 'auth.logout', before: null, after: null })], next_cursor: null }
    ])
    const wrapper = await mountPage()

    await wrapper.get('[data-test="audit-load-more"]').trigger('click')
    await flushPromises()

    expect(listCalls(fetchFn).at(-1)?.get('cursor')).toBe('c1')
    expect(wrapper.findAll('[data-test="data-row"]')).toHaveLength(2)
    expect(wrapper.find('[data-test="audit-load-more"]').exists()).toBe(false)
  })

  it('shows a translated error by code', async () => {
    stubApi([{ code: 'audit.invalid_date_range', message: 'x', fields: { date_from: 'after_date_to' } }])
    const wrapper = await mountPage()

    expect(wrapper.get('[data-test="audit-error"]').text()).toContain(messages.en.errors.audit.invalid_date_range)
  })
})
