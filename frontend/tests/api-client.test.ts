import { describe, expect, it, vi } from 'vitest'
import { ApiError, createApiClient, type FetchFn } from '../src/core/api/client'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('api client', () => {
  it('get health calls /api/health and returns the body', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => jsonResponse({ status: 'ok', version: '0.1.0' }))
    const client = createApiClient(fetchFn)

    await expect(client.getHealth()).resolves.toEqual({ status: 'ok', version: '0.1.0' })
    expect(fetchFn).toHaveBeenCalledOnce()
    expect(fetchFn.mock.calls[0]?.[0]).toBe('/api/health')
  })

  it('maps an error body code to ApiError', async () => {
    const client = createApiClient(async () => jsonResponse({ code: 'maintenance' }, 503))

    await expect(client.getHealth()).rejects.toMatchObject({ code: 'maintenance', status: 503 })
  })

  it('falls back to an http status code when the body has no code', async () => {
    const client = createApiClient(async () => new Response('bad gateway', { status: 502 }))

    await expect(client.getHealth()).rejects.toMatchObject({ code: 'http_502', status: 502 })
  })

  it('maps a failed fetch to a network error', async () => {
    const client = createApiClient(async () => {
      throw new TypeError('failed')
    })

    const error = await client.getHealth().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ code: 'network', status: 0 })
  })
})
