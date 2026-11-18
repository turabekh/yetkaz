import { afterEach, describe, expect, it, vi } from 'vitest'
import { createApiClient } from '../src/core/api/client'
import { cartApi, cartRequestTimeoutMs } from '../src/core/api/cart'
import { ApiError } from '../src/core/api/errors'

afterEach(() => {
  vi.useRealTimers()
})

describe('cart request timeout', () => {
  it('aborts a hung cart request so the write queue can move on', async () => {
    vi.useFakeTimers()
    const fetchFn = vi.fn(
      (_url: string, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
        })
    )
    const api = cartApi(createApiClient(fetchFn))
    const pending = api.setQty('p1', '1')
    const outcome = pending.then(
      () => 'resolved',
      (error: unknown) => error
    )
    await vi.advanceTimersByTimeAsync(cartRequestTimeoutMs - 1)
    expect(fetchFn).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    const error = await outcome
    expect(error).toBeInstanceOf(ApiError)
  })
})
