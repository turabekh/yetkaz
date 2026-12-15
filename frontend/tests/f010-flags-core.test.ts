import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createApiClient } from '../src/core/api/client'
import { flagKeys, isFlagKey } from '../src/core/flags/keys'
import { flagKeysReadIn, unregisteredFlagReads } from '../src/core/flags/scan'
import { useFlagsStore } from '../src/core/stores/flags'
import { adminNav, visibleNav } from '../src/core/domain/adminNav'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return sourceFiles(path)
    return /\.(ts|vue)$/.test(name) ? [path] : []
  })
}

const srcRoot = join(__dirname, '..', 'src')

describe('flags store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('reports every flag off before it has loaded', () => {
    const flags = useFlagsStore()
    expect(flags.state).toBe('idle')
    expect(flagKeys.map((key) => flags.on(key))).toEqual(flagKeys.map(() => false))
  })

  it('loads values from the public endpoint', async () => {
    const fetchFn = vi.fn<(url: string) => Promise<Response>>(async () => json({ flags: { 'pay.click': true, 'pos.enabled': false } }))
    const flags = useFlagsStore()
    await flags.load(createApiClient(fetchFn))
    expect(fetchFn.mock.calls[0]?.[0]).toBe('/api/flags')
    expect(flags.state).toBe('ready')
    expect(flags.on('pay.click')).toBe(true)
    expect(flags.on('pos.enabled')).toBe(false)
    expect(flags.on('voice.app_mic')).toBe(false)
  })

  it('ignores keys the frontend does not know and non-boolean values', async () => {
    const flags = useFlagsStore()
    await flags.load(createApiClient(async () => json({ flags: { 'shop.secret': true, 'pay.payme': 'yes' } })))
    expect(flags.values).toEqual({})
    expect(flags.on('pay.payme')).toBe(false)
  })

  it('leaves every flag off when loading fails', async () => {
    const flags = useFlagsStore()
    flags.apply('pay.click', true)
    await flags.load(createApiClient(async () => json({ code: 'internal', message: 'x' }, 500)))
    expect(flags.state).toBe('error')
    expect(flags.on('pay.click')).toBe(false)
  })

  it('leaves every flag off when the network is down', async () => {
    const flags = useFlagsStore()
    await flags.load(
      createApiClient(async () => {
        throw new TypeError('offline')
      })
    )
    expect(flags.state).toBe('error')
    expect(flags.on('admin.dev_page')).toBe(false)
  })

  it('types on() to the registered keys', () => {
    const flags = useFlagsStore()
    // @ts-expect-error unregistered keys do not compile
    expect(flags.on('pay.cash')).toBe(false)
    expect(isFlagKey('pay.cash')).toBe(false)
    expect(isFlagKey('pay.click')).toBe(true)
  })
})

describe('flag keys', () => {
  it('lists each initial flag once', () => {
    expect(new Set(flagKeys).size).toBe(flagKeys.length)
    expect([...flagKeys].sort()).toEqual(
      ['admin.dev_page', 'auth.sms_otp', 'delivery.yandex_api', 'orders.enabled', 'pay.click', 'pay.payme', 'pos.enabled', 'voice.app_mic', 'voice.auto_propose', 'voice.orders']
    )
  })

  it('finds literal flag reads in source text', () => {
    const source = "if (flags.on('pay.click')) x()\nconst y = store.on(\"voice.app_mic\")\nel.on('click', h)"
    expect(flagKeysReadIn(source)).toEqual(['pay.click', 'voice.app_mic'])
  })

  it('catches a read of an unregistered flag', () => {
    const source = "const shown = flags.on('pay.cash_on_delivery')"
    expect(unregisteredFlagReads(source, flagKeys)).toEqual(['pay.cash_on_delivery'])
  })

  it('source only reads registered flags', () => {
    const offenders = sourceFiles(srcRoot).flatMap((path) =>
      unregisteredFlagReads(readFileSync(path, 'utf8'), flagKeys).map((key) => `${relative(srcRoot, path)}: ${key}`)
    )
    expect(offenders).toEqual([])
  })
})

describe('admin nav', () => {
  it('shows the flags page to owner and admin only', () => {
    expect(adminNav.some((item) => item.to === '/admin/flags')).toBe(true)
    expect(visibleNav(['admin']).map((item) => item.name)).toContain('admin-flags')
    expect(visibleNav(['operator']).map((item) => item.name)).not.toContain('admin-flags')
  })
})
