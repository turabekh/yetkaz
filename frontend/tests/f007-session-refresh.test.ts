import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createApiClient, type FetchFn } from '../src/core/api/client'
import { useSessionStore } from '../src/core/stores/session'

const owner = { id: 'u1', store_id: 's1', username: 'ali', roles: ['owner'], locale: 'uz' }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const expired = () => json({ code: 'auth.session_expired', message: 'x', fields: null }, 401)

function pathsOf(fetchFn: ReturnType<typeof vi.fn<FetchFn>>): string[] {
  return fetchFn.mock.calls.map(([url, init]) => `${init?.method ?? 'GET'} ${url}`)
}

describe('refresh once then retry', () => {
  it('refreshes after an expired session and retries the request once', async () => {
    let meCalls = 0
    const fetchFn = vi.fn<FetchFn>(async (url) => {
      if (url === '/api/auth/refresh') return json(owner)
      meCalls += 1
      return meCalls === 1 ? expired() : json(owner)
    })

    await expect(createApiClient(fetchFn).me()).resolves.toEqual(owner)
    expect(pathsOf(fetchFn)).toEqual(['GET /api/auth/me', 'POST /api/auth/refresh', 'GET /api/auth/me'])
  })

  it('gives up without looping when the refresh fails', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => expired())

    await expect(createApiClient(fetchFn).me()).rejects.toMatchObject({ code: 'auth.session_expired', status: 401 })
    expect(pathsOf(fetchFn)).toEqual(['GET /api/auth/me', 'POST /api/auth/refresh'])
  })

  it('retries only once even if the retried call expires again', async () => {
    const fetchFn = vi.fn<FetchFn>(async (url) => (url === '/api/auth/refresh' ? json(owner) : expired()))

    await expect(createApiClient(fetchFn).me()).rejects.toMatchObject({ code: 'auth.session_expired' })
    expect(pathsOf(fetchFn)).toEqual(['GET /api/auth/me', 'POST /api/auth/refresh', 'GET /api/auth/me'])
  })

  it('concurrent expired requests share one refresh', async () => {
    let refreshed = false
    const fetchFn = vi.fn<FetchFn>(async (url) => {
      if (url === '/api/auth/refresh') {
        await Promise.resolve()
        refreshed = true
        return json(owner)
      }
      return refreshed ? json(owner) : expired()
    })
    const client = createApiClient(fetchFn)

    await Promise.all([client.me(), client.me(), client.me()])
    expect(pathsOf(fetchFn).filter((call) => call.endsWith('/refresh'))).toHaveLength(1)
  })

  it.each([
    ['auth.not_signed_in', 401],
    ['auth.forbidden_role', 403]
  ])('does not refresh on %s', async (code, status) => {
    const fetchFn = vi.fn<FetchFn>(async () => json({ code, message: code, fields: null }, status))

    await expect(createApiClient(fetchFn).me()).rejects.toMatchObject({ code })
    expect(fetchFn).toHaveBeenCalledOnce()
  })

  it('login never triggers a refresh', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => expired())

    await expect(createApiClient(fetchFn).login({ username: 'ali', password: 'x' })).rejects.toMatchObject({
      code: 'auth.session_expired'
    })
    expect(pathsOf(fetchFn)).toEqual(['POST /api/auth/login'])
  })

  it('login posts the credentials as JSON', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => json(owner))

    await createApiClient(fetchFn).login({ username: 'ali', password: 'secret-secret' })
    const init = fetchFn.mock.calls[0]?.[1]
    expect(init?.method).toBe('POST')
    expect(JSON.parse(String(init?.body))).toEqual({ username: 'ali', password: 'secret-secret' })
  })

  it('logout accepts an empty 204', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => new Response(null, { status: 204 }))

    await expect(createApiClient(fetchFn).logout()).resolves.toBeUndefined()
  })
})

describe('session store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('loadMe signs in when /me answers', async () => {
    const session = useSessionStore()
    await session.loadMe(createApiClient(async () => json(owner)))

    expect(session.status).toBe('signed_in')
    expect(session.roles).toEqual(['owner'])
  })

  it('loadMe treats 401 as signed out without an error', async () => {
    const session = useSessionStore()
    await session.loadMe(createApiClient(async () => json({ code: 'auth.not_signed_in' }, 401)))

    expect(session.status).toBe('signed_out')
    expect(session.roles).toBeNull()
    expect(session.errorCode).toBeNull()
  })

  it('ensureLoaded asks the server only once', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => json(owner))
    const client = createApiClient(fetchFn)
    const session = useSessionStore()

    await session.ensureLoaded(client)
    await session.ensureLoaded(client)
    expect(fetchFn).toHaveBeenCalledOnce()
  })

  it('login failure keeps the code and stays signed out', async () => {
    const session = useSessionStore()
    const ok = await session.login(
      { username: ' ali ', password: 'wrong' },
      createApiClient(async () => json({ code: 'auth.invalid_credentials' }, 401))
    )

    expect(ok).toBe(false)
    expect(session.errorCode).toBe('auth.invalid_credentials')
    expect(session.status).not.toBe('signed_in')
    expect(session.pending).toBe(false)
  })

  it('logout signs out even when the server call fails', async () => {
    const session = useSessionStore()
    await session.loadMe(createApiClient(async () => json(owner)))
    await session.logout(
      createApiClient(async () => {
        throw new TypeError('offline')
      })
    )

    expect(session.status).toBe('signed_out')
    expect(session.me).toBeNull()
  })
})

describe('session lost', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('calls onSessionLost once when the refresh fails, even for concurrent requests', async () => {
    const onSessionLost = vi.fn()
    const client = createApiClient(async () => expired(), '/api', { onSessionLost })

    await Promise.allSettled([client.me(), client.me(), client.me()])
    expect(onSessionLost).toHaveBeenCalledOnce()
  })

  it('does not call onSessionLost when the refresh succeeds', async () => {
    const onSessionLost = vi.fn()
    let meCalls = 0
    const client = createApiClient(
      async (url) => {
        if (url === '/api/auth/refresh') return json(owner)
        meCalls += 1
        return meCalls === 1 ? expired() : json(owner)
      },
      '/api',
      { onSessionLost }
    )

    await client.me()
    expect(onSessionLost).not.toHaveBeenCalled()
  })

  it('a failed refresh signs the store out', async () => {
    const session = useSessionStore()
    let alive = true
    const client = createApiClient(async () => (alive ? json(owner) : expired()), '/api', {
      onSessionLost: () => session.sessionLost()
    })
    await session.loadMe(client)
    expect(session.status).toBe('signed_in')

    alive = false
    await expect(client.me()).rejects.toMatchObject({ code: 'auth.session_expired' })

    expect(session.status).toBe('signed_out')
    expect(session.me).toBeNull()
    expect(session.roles).toBeNull()
  })

  it.each([
    ['auth.too_many_attempts', 429],
    ['auth.session_expired', 429]
  ])('a %s %s never triggers a refresh', async (code, status) => {
    const fetchFn = vi.fn<FetchFn>(async () => json({ code, message: code, fields: null }, status))

    await expect(createApiClient(fetchFn).me()).rejects.toMatchObject({ code, status })
    expect(pathsOf(fetchFn)).toEqual(['GET /api/auth/me'])
  })

  it('login throttling keeps the code without a refresh', async () => {
    const fetchFn = vi.fn<FetchFn>(async () => json({ code: 'auth.too_many_attempts', message: 'x', fields: null }, 429))
    const session = useSessionStore()

    expect(await session.login({ username: 'ali', password: 'x' }, createApiClient(fetchFn))).toBe(false)
    expect(session.errorCode).toBe('auth.too_many_attempts')
    expect(pathsOf(fetchFn)).toEqual(['POST /api/auth/login'])
  })
})
