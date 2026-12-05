import { afterEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type RouteRecordRaw } from 'vue-router'
import { routes } from '../src/router/routes'
import { installGuards } from '../src/router/guards'
import { androidShellAllowsRoute, androidShellUserAgentMarker, isAndroidShell } from '../src/core/androidShell'
import { androidShellConfig, paymentHosts, userAgentMarker } from '../android-shell/capacitor.config'

vi.hoisted(() => {
  process.env.YETKAZ_APP_URL = 'https://shop.example.uz/'
})

const blank = { template: '<div />' }
const shellUserAgent = `Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile ${androidShellUserAgentMarker}`
const browserUserAgent = 'Mozilla/5.0 (Linux; Android 14) Chrome/130 Mobile'

function withBlankComponents(records: RouteRecordRaw[]): RouteRecordRaw[] {
  return records.map((record) => {
    if ('redirect' in record && record.redirect) return record
    return { ...record, component: blank, children: record.children ? withBlankComponents(record.children) : [] } as RouteRecordRaw
  })
}

async function visit(path: string, userAgent: string) {
  setActivePinia(createPinia())
  const router = createRouter({ history: createMemoryHistory(), routes: withBlankComponents(routes) })
  installGuards(router, () => userAgent)
  await router.push(path)
  return router.currentRoute.value
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('F-408 android shell', () => {
  it('recognises the shell only by its user agent marker', () => {
    expect(isAndroidShell(shellUserAgent)).toBe(true)
    expect(isAndroidShell(browserUserAgent)).toBe(false)
    expect(isAndroidShell(undefined)).toBe(false)
  })

  it('allows only customer routes', () => {
    expect(androidShellAllowsRoute('customer-cart')).toBe(true)
    expect(androidShellAllowsRoute('staff-home')).toBe(false)
    expect(androidShellAllowsRoute('login')).toBe(false)
    expect(androidShellAllowsRoute(undefined)).toBe(false)
  })

  it.each(['/staff', '/admin', '/admin/flags', '/login', '/forbidden'])('sends %s back to the customer home inside the shell', async (path) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('{}', { status: 500 })))
    const route = await visit(path, shellUserAgent)
    expect(route.name).toBe('customer-home')
  })

  it.each(['/', '/cart', '/search', '/account/sign-in'])('keeps the customer route %s inside the shell', async (path) => {
    const route = await visit(path, shellUserAgent)
    expect(route.fullPath).toBe(path)
  })

  it('leaves the staff sign-in reachable in a normal browser', async () => {
    const route = await visit('/login', browserUserAgent)
    expect(route.name).toBe('login')
  })

  it('tags the shell web view with the marker the app checks', () => {
    expect(userAgentMarker).toBe(androidShellUserAgentMarker)
    const config = androidShellConfig('https://shop.example.uz/')
    expect(config.appendUserAgent).toBe(androidShellUserAgentMarker)
    expect(config.server.url).toBe('https://shop.example.uz/')
    expect(config.server.cleartext).toBe(false)
  })

  it('keeps Click and Payme checkout pages inside the web view', () => {
    const allowed = androidShellConfig('https://shop.example.uz/').server.allowNavigation
    expect(allowed).toEqual(expect.arrayContaining(['my.click.uz', 'checkout.paycom.uz', 'test.paycom.uz']))
    expect(allowed).toEqual([...paymentHosts])
  })

  it('sends a signed-out payment return to the customer sign-in inside the shell', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ code: 'auth.unauthenticated' }), { status: 401, headers: { 'content-type': 'application/json' } })))
    const route = await visit('/orders/abc', shellUserAgent)
    expect(route.name).toBe('customer-sign-in')
  })

  it('refuses to build without an https app address', () => {
    expect(() => androidShellConfig(undefined)).toThrow('YETKAZ_APP_URL')
    expect(() => androidShellConfig('http://shop.example.uz/')).toThrow('YETKAZ_APP_URL')
  })
})
