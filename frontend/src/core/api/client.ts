import type { Health } from './types'
import { apiErrorFromResponse, networkError } from './errors'

export { ApiError } from './errors'

export type FetchFn = (input: string, init?: RequestInit) => Promise<Response>

export function createApiClient(fetchFn: FetchFn = (input, init) => fetch(input, init), baseUrl = '/api') {
  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response
    try {
      response = await fetchFn(`${baseUrl}${path}`, {
        ...init,
        headers: { Accept: 'application/json', ...init?.headers }
      })
    } catch {
      throw networkError()
    }
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null)
      throw apiErrorFromResponse(response.status, body)
    }
    return (await response.json()) as T
  }

  return {
    getHealth: () => request<Health>('/health')
  }
}

export type ApiClient = ReturnType<typeof createApiClient>

export const api: ApiClient = createApiClient()
