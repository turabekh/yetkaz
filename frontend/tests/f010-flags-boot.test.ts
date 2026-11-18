import { describe, expect, it, vi } from 'vitest'
import { createApp } from 'vue'
import type { Pinia } from 'pinia'
import { useFlagsStore } from '../src/core/stores/flags'

vi.mock('#q-app', () => ({ defineBoot: (fn: unknown) => fn }))

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

async function runBoot(fetchFn: (url: string) => Promise<Response>) {
  vi.stubGlobal('fetch', vi.fn(fetchFn))
  const boot = (await import('../src/boot/app')).default as unknown as (context: { app: ReturnType<typeof createApp> }) => void
  const app = createApp({})
  boot({ app })
  const flags = useFlagsStore(app.config.globalProperties.$pinia as Pinia)
  await vi.waitFor(() => {
    expect(flags.state).not.toBe('loading')
  })
  vi.unstubAllGlobals()
  return flags
}

describe('boot', () => {
  it('loads the flags store at start', async () => {
    const flags = await runBoot(async () => json({ flags: { 'pos.enabled': true } }))
    expect(flags.state).toBe('ready')
    expect(flags.on('pos.enabled')).toBe(true)
  })

  it('does not block or throw when flags fail to load', async () => {
    const flags = await runBoot(async () => {
      throw new TypeError('offline')
    })
    expect(flags.state).toBe('error')
    expect(flags.on('pos.enabled')).toBe(false)
  })
})
