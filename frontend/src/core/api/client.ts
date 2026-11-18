import type { Health } from './types'

export type FetchFn = (input: string, init?: RequestInit) => Promise<Response>

export class ApiError extends Error {
  constructor(
    readonly code: string,
    readonly status: number
  ) {
    super(code)
    this.name = 'ApiError'
  }
}

export function createApiClient(fetchFn: FetchFn = (input, init) => fetch(input, init), baseUrl = '/api') {
  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response
    try {
      response = await fetchFn(`${baseUrl}${path}`, {
        ...init,
        headers: { Accept: 'application/json', ...init?.headers }
      })
    } catch {
      throw new ApiError('network', 0)
    }
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null)
      const code =
        typeof body === 'object' && body !== null && 'code' in body && typeof body.code === 'string'
          ? body.code
          : `http_${response.status}`
      throw new ApiError(code, response.status)
    }
    return (await response.json()) as T
  }

  return {
    getHealth: () => request<Health>('/health')
  }
}

export type ApiClient = ReturnType<typeof createApiClient>

export const api: ApiClient = createApiClient()
