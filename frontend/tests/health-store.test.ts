import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { ApiError, createApiClient, type ApiClient } from '../src/core/api/client'
import { useHealthStore } from '../src/core/stores/health'

function clientReturning(getHealth: ApiClient['getHealth']): ApiClient {
  return { ...createApiClient(), getHealth }
}

describe('health store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('starts idle', () => {
    expect(useHealthStore().state).toBe('idle')
  })

  it('is ok with the version when the backend answers ok', async () => {
    const store = useHealthStore()
    await store.check(clientReturning(async () => ({ status: 'ok', version: '0.1.0' })))

    expect(store.state).toBe('ok')
    expect(store.version).toBe('0.1.0')
  })

  it('is down with the error code when the call fails', async () => {
    const store = useHealthStore()
    await store.check(
      clientReturning(async () => {
        throw new ApiError('network', 0)
      })
    )

    expect(store.state).toBe('down')
    expect(store.errorCode).toBe('network')
    expect(store.version).toBeNull()
  })

  it('is loading while the call is in flight', async () => {
    const store = useHealthStore()
    let release: () => void = () => undefined
    const pending = store.check(
      clientReturning(
        () =>
          new Promise((resolve) => {
            release = () => resolve({ status: 'ok', version: '0.1.0' })
          })
      )
    )

    expect(store.state).toBe('loading')
    release()
    await pending
    expect(store.state).toBe('ok')
  })
})
