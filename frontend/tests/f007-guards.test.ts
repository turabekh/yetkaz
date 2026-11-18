import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type RouteRecordRaw } from 'vue-router'
import { routes } from '../src/router/routes'
import { flushPromises } from '@vue/test-utils'
import { installGuards, installSessionLoss } from '../src/router/guards'
import { createApiClient } from '../src/core/api/client'
import { useSessionStore } from '../src/core/stores/session'
import { roles } from '../src/core/api/types'

const blank = { template: '<div />' }

function withBlankComponents(records: RouteRecordRaw[]): RouteRecordRaw[] {
  return records.map((record) => {
    if ('redirect' in record && record.redirect) return record
    return {
      ...record,
      component: blank,
      children: record.children ? withBlankComponents(record.children) : []
    } as RouteRecordRaw
  })
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function signedInAs(userRoles: string[] | null) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      userRoles === null
        ? json({ code: 'auth.not_signed_in' }, 401)
        : json({ id: 'u1', store_id: 's1', username: 'ali', roles: userRoles, locale: 'uz' })
    )
  )
}

async function visit(path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes: withBlankComponents(routes) })
  installGuards(router)
  await router.push(path)
  return router.currentRoute.value
}

const adminRoles = new Set(['owner', 'admin'])

describe('route guards', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  it.each(roles.flatMap((role) => ['/', '/staff', '/admin', '/admin/dev/components'].map((path) => [role, path] as const)))(
    '%s visiting %s',
    async (role, path) => {
      signedInAs([role])
      const route = await visit(path)
      const allowed = path === '/' || path === '/staff' || adminRoles.has(role)
      expect(route.path).toBe(allowed ? path : '/forbidden')
      if (!allowed) expect(route.query.from).toBe(path)
    }
  )

  it.each(['/staff', '/admin', '/admin/dev/components?tab=1'])('signed out on %s goes to login with next', async (path) => {
    signedInAs(null)
    const route = await visit(path)
    expect(route.path).toBe('/login')
    expect(route.query.next).toBe(path)
  })

  it.each(['/', '/login'])('signed out may open %s', async (path) => {
    signedInAs(null)
    const route = await visit(path)
    expect(route.path).toBe(path)
  })
})

describe('session lost while signed in', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  const owner = { id: 'u1', store_id: 's1', username: 'ali', roles: ['owner'], locale: 'uz' }
  const expired = () => json({ code: 'auth.session_expired', message: 'x', fields: null }, 401)

  async function signedInRouterAt(path: string) {
    let alive = true
    vi.stubGlobal('fetch', vi.fn(async () => (alive ? json(owner) : expired())))
    const client = createApiClient()
    const router = createRouter({ history: createMemoryHistory(), routes: withBlankComponents(routes) })
    installGuards(router)
    installSessionLoss(router, client)
    await router.push(path)
    return {
      router,
      client,
      kill: () => {
        alive = false
      }
    }
  }

  it('redirects from the current route to login with next, then guards keep /admin closed', async () => {
    const { router, client, kill } = await signedInRouterAt('/admin/dev/components?tab=1')
    expect(router.currentRoute.value.path).toBe('/admin/dev/components')

    kill()
    await expect(client.me()).rejects.toMatchObject({ code: 'auth.session_expired' })
    await flushPromises()

    expect(useSessionStore().status).toBe('signed_out')
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.next).toBe('/admin/dev/components?tab=1')

    await router.push('/admin')
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.next).toBe('/admin')
  })

  it('stays on a public page when the session is lost there', async () => {
    const { router, client, kill } = await signedInRouterAt('/admin')
    await router.push('/')

    kill()
    await client.me().catch(() => undefined)
    await flushPromises()

    expect(useSessionStore().status).toBe('signed_out')
    expect(router.currentRoute.value.path).toBe('/')
  })
})
