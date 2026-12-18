import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { diffSnapshots, formatDiffValue } from '../src/core/domain/diff'
import { auditQuery, auditSummary, emptyAuditFilters, formatAuditTime } from '../src/core/domain/audit'
import { visibleNav } from '../src/core/domain/adminNav'
import { useAuditStore } from '../src/core/stores/audit'
import { createApiClient } from '../src/core/api/client'
import { hasMessage } from '../src/core/i18n/keys'
import { messages } from '../src/core/i18n'
import type { AuditEntry } from '../src/core/api/types'

function entry(overrides: Partial<AuditEntry> = {}): AuditEntry {
  return {
    id: 'e1',
    created_at: '2026-11-18T05:06:07Z',
    actor_id: 'u1',
    actor_username: 'ali',
    impersonator_id: null,
    impersonator_username: null,
    action: 'auth.login',
    entity: 'user',
    entity_id: 'u1',
    before: null,
    after: { username: 'ali', roles: ['owner'] },
    ip: null,
    ...overrides
  }
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('diffSnapshots', () => {
  const cases: { name: string; before: Record<string, unknown> | null; after: Record<string, unknown> | null; expected: [string, string][] }[] = [
    { name: 'both empty', before: null, after: null, expected: [] },
    { name: 'created', before: null, after: { a: 1 }, expected: [['a', 'added']] },
    { name: 'deleted', before: { a: 1 }, after: null, expected: [['a', 'removed']] },
    {
      name: 'mixed',
      before: { a: 1, b: 'x', c: true },
      after: { a: 2, b: 'x', d: null },
      expected: [['a', 'changed'], ['b', 'unchanged'], ['c', 'removed'], ['d', 'added']]
    },
    {
      name: 'nested keys as dotted paths',
      before: { price: { sell: 100, buy: 80 } },
      after: { price: { sell: 120, buy: 80 } },
      expected: [['price.buy', 'unchanged'], ['price.sell', 'changed']]
    },
    { name: 'arrays compared whole', before: { roles: ['a', 'b'] }, after: { roles: ['a'] }, expected: [['roles', 'changed']] },
    { name: 'same arrays unchanged', before: { roles: ['a'] }, after: { roles: ['a'] }, expected: [['roles', 'unchanged']] }
  ]

  it.each(cases)('$name', ({ before, after, expected }) => {
    expect(diffSnapshots(before, after).map((row) => [row.path, row.kind])).toEqual(expected)
  })

  it('keeps both values for a changed key', () => {
    expect(diffSnapshots({ a: 1 }, { a: 2 })[0]).toEqual({ path: 'a', kind: 'changed', before: 1, after: 2 })
  })

  it('formats values for display', () => {
    expect(formatDiffValue(undefined)).toBe('')
    expect(formatDiffValue('ali')).toBe('ali')
    expect(formatDiffValue(['a'])).toBe('["a"]')
    expect(formatDiffValue(null)).toBe('null')
  })
})

describe('auditQuery', () => {
  it('sends only set filters, dates and the limit', () => {
    const query = auditQuery({ ...emptyAuditFilters(), action: 'auth.login', dateFrom: '2026-11-01', dateTo: '2026-11-18' })
    expect(Object.fromEntries(new URLSearchParams(query))).toEqual({
      action: 'auth.login',
      date_from: '2026-11-01',
      date_to: '2026-11-18',
      limit: '50'
    })
  })

  it('adds the cursor and actor', () => {
    const params = new URLSearchParams(auditQuery({ ...emptyAuditFilters(), actorId: 'u1', entity: 'user' }, 'abc'))
    expect(params.get('actor_id')).toBe('u1')
    expect(params.get('entity')).toBe('user')
    expect(params.get('cursor')).toBe('abc')
  })
})

describe('auditSummary', () => {
  it.each([
    [entry(), 'audit.summary.login', { username: 'ali' }],
    [entry({ action: 'auth.login_failed', after: { username: 'zara', reason: 'wrong_password' } }), 'audit.summary.loginFailed.wrong_password', { username: 'zara' }],
    [entry({ action: 'auth.login_failed', after: { username: 'sam', reason: 'odd' } }), 'audit.summary.loginFailed.other', { username: 'sam' }],
    [entry({ action: 'auth.logout', after: null }), 'audit.summary.logout', {}],
    [entry({ action: 'user.updated', after: null, before: { username: 'ali' } }), 'audit.summary.subject', { name: 'ali' }],
    [entry({ action: 'product.updated', after: { price: 1 } }), 'audit.summary.entityId', { id: 'u1' }]
  ])('derives %#', (value, key, params) => {
    expect(auditSummary(value)).toEqual({ key, params })
  })

  it('returns null with nothing to say', () => {
    expect(auditSummary(entry({ action: 'x', after: null, entity_id: null }))).toBeNull()
  })

  it('every summary key and new error code exists in all catalogues', () => {
    const keys = [
      'audit.summary.login',
      'audit.summary.logout',
      'audit.summary.subject',
      'audit.summary.entityId',
      ...['unknown_user', 'wrong_password', 'inactive', 'other'].map((reason) => `audit.summary.loginFailed.${reason}`),
      'errors.audit.invalid_cursor',
      'errors.audit.invalid_date_range'
    ]
    for (const catalogue of Object.values(messages)) for (const key of keys) expect(hasMessage(catalogue, key)).toBe(true)
  })
})

describe('formatAuditTime', () => {
  it('shows store time in Asia/Tashkent by default', () => {
    expect(formatAuditTime('2026-11-17T21:00:00Z', 'en')).toBe('18/11/2026, 02:00:00')
  })

  it('renders a fixed time in the given zone', () => {
    expect(formatAuditTime('2026-11-18T05:06:07Z', 'en', 'UTC')).toBe('18/11/2026, 05:06:07')
  })

  it('returns the raw value when it is not a date', () => {
    expect(formatAuditTime('nope', 'en')).toBe('nope')
  })
})

describe('admin nav', () => {
  it('shows entries for admin roles only', () => {
    expect(visibleNav(['owner']).map((item) => item.to)).toEqual(['/admin', '/admin/orders', '/admin/payments', '/admin/products', '/admin/products/import', '/admin/scan', '/admin/suppliers', '/admin/stock', '/admin/receipts', '/admin/stock/adjust', '/admin/stocktakes', '/admin/reports', '/admin/share', '/admin/categories', '/admin/delivery-zones', '/admin/branding', '/admin/staff', '/admin/aliases', '/admin/audit', '/admin/settings', '/admin/connections', '/admin/flags', '/admin/dev/components'])
    expect(visibleNav(['picker'])).toEqual([])
    expect(visibleNav(null)).toEqual([])
  })
})

describe('audit store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('searches with the filters and appends the next page with the cursor', async () => {
    const fetchFn = vi
      .fn()
      .mockResolvedValueOnce(json({ items: [entry()], next_cursor: 'c1' }))
      .mockResolvedValueOnce(json({ items: [entry({ id: 'e2' })], next_cursor: null }))
    const client = createApiClient(fetchFn)
    const store = useAuditStore()
    store.setFilter('dateFrom', '2026-11-01')
    store.setFilter('action', '')

    await store.search(client)
    await store.loadMore(client)

    expect(fetchFn.mock.calls[0]?.[0]).toBe('/api/admin/audit?date_from=2026-11-01&limit=50')
    expect(fetchFn.mock.calls[1]?.[0]).toBe('/api/admin/audit?date_from=2026-11-01&cursor=c1&limit=50')
    expect(store.items.map((item) => item.id)).toEqual(['e1', 'e2'])
    expect(store.hasMore).toBe(false)
  })

  it('keeps the error code when the range is reversed', async () => {
    const client = createApiClient(vi.fn(async () => json({ code: 'audit.invalid_date_range', message: 'x', fields: { date_from: 'after_date_to' } }, 422)))
    const store = useAuditStore()

    await store.search(client)

    expect(store.state).toBe('error')
    expect(store.errorCode).toBe('audit.invalid_date_range')
  })
})
