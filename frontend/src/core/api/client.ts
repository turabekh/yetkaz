import type {
  AdminFlag,
  AdminFlagList,
  AuditFacets,
  AuditPage,
  DevAvailability,
  DevHealth,
  DevSummary,
  Health,
  CustomerLoginInput,
  CustomerRegisterInput,
  LoginInput,
  ProfileUpdateInput,
  Me,
  PublicFlags,
  TelegramLinkCode,
  Setting,
  SettingsList,
  TelegramStatus,
  StaffCreateInput,
  StaffList,
  StaffMember,
  Role
} from './types'
import { ApiError, apiErrorFromResponse, networkError } from './errors'

export { ApiError } from './errors'

export interface DownloadedFile {
  blob: Blob
  filename: string | null
}

export function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header)
  if (encoded?.[1]) {
    try {
      return decodeURIComponent(encoded[1].trim())
    } catch {
      return null
    }
  }
  const quoted = /filename="([^"]+)"/i.exec(header) ?? /filename=([^;]+)/i.exec(header)
  return quoted?.[1]?.trim() ?? null
}

export type FetchFn = (input: string, init?: RequestInit) => Promise<Response>

export interface ApiClientOptions {
  onSessionLost?: () => void
  onImpersonationEnded?: () => void
}

interface RequestOptions {
  retryOnExpiry?: boolean
}

const sessionExpired = 'auth.session_expired'
const impersonationEnded = 'impersonation.ended'

export function createApiClient(
  fetchFn: FetchFn = (input, init) => fetch(input, init),
  baseUrl = '/api',
  options: ApiClientOptions = {}
) {
  let refreshing: Promise<boolean> | null = null
  let onSessionLost = options.onSessionLost
  let onImpersonationEnded = options.onImpersonationEnded

  async function send<T>(path: string, init?: RequestInit): Promise<T> {
    return (await sendWithStatus<T>(path, init)).data
  }

  async function sendRaw(path: string, init?: RequestInit, accept = 'application/json'): Promise<Response> {
    let response: Response
    try {
      response = await fetchFn(`${baseUrl}${path}`, {
        credentials: 'same-origin',
        ...init,
        headers: { Accept: accept, ...init?.headers }
      })
    } catch {
      throw networkError()
    }
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null)
      const error = apiErrorFromResponse(response.status, body)
      if (error.status === 409 && error.code === impersonationEnded) onImpersonationEnded?.()
      throw error
    }
    return response
  }

  async function sendWithStatus<T>(path: string, init?: RequestInit): Promise<{ status: number; data: T }> {
    const response = await sendRaw(path, init)
    if (response.status === 204) return { status: 204, data: undefined as T }
    return { status: response.status, data: (await response.json()) as T }
  }

  function refreshOnce(): Promise<boolean> {
    refreshing ??= send<Me>('/auth/refresh', { method: 'POST' })
      .then(() => true)
      .catch(() => {
        onSessionLost?.()
        return false
      })
      .finally(() => {
        refreshing = null
      })
    return refreshing
  }

  async function request<T>(path: string, init?: RequestInit, options: RequestOptions = {}): Promise<T> {
    return (await requestWithStatus<T>(path, init, options)).data
  }

  async function requestWithStatus<T>(path: string, init?: RequestInit, options: RequestOptions = {}): Promise<{ status: number; data: T }> {
    const retryOnExpiry = options.retryOnExpiry ?? true
    try {
      return await sendWithStatus<T>(path, init)
    } catch (error) {
      if (!retryOnExpiry || !(error instanceof ApiError) || error.status !== 401 || error.code !== sessionExpired)
        throw error
      if (!(await refreshOnce())) throw error
      return sendWithStatus<T>(path, init)
    }
  }

  async function withRefresh<T>(attempt: () => Promise<T>): Promise<T> {
    try {
      return await attempt()
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 401 || error.code !== sessionExpired) throw error
      if (!(await refreshOnce())) throw error
      return attempt()
    }
  }

  async function download(path: string, accept = 'text/csv'): Promise<DownloadedFile> {
    return withRefresh(async () => {
      const response = await sendRaw(path, undefined, accept)
      return { blob: await response.blob(), filename: filenameFromDisposition(response.headers.get('Content-Disposition')) }
    })
  }

  function postJson<T>(path: string, body: unknown, options?: RequestOptions): Promise<T> {
    return request<T>(
      path,
      { method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } },
      options
    )
  }

  return {
    request,
    requestWithStatus,
    download,
    getHealth: () => request<Health>('/health'),
    login: (input: LoginInput) => postJson<Me>('/auth/login', input, { retryOnExpiry: false }),
    logout: () => request<void>('/auth/logout', { method: 'POST' }, { retryOnExpiry: false }),
    me: () => request<Me>('/auth/me'),
    registerCustomer: (input: CustomerRegisterInput) =>
      postJson<Me>('/auth/customer/register', input, { retryOnExpiry: false }),
    loginCustomer: (input: CustomerLoginInput) => postJson<Me>('/auth/customer/login', input, { retryOnExpiry: false }),
    telegramWebAppSignIn: (initData: string) =>
      postJson<Me>('/auth/telegram-webapp', { init_data: initData }, { retryOnExpiry: false }),
    createTelegramLinkCode: () => postJson<TelegramLinkCode>('/auth/me/telegram/link-code', {}),
    unlinkTelegram: () => request<Me>('/auth/me/telegram', { method: 'DELETE' }),
    updateProfile: (input: ProfileUpdateInput) =>
      request<Me>('/auth/me/profile', {
        method: 'PATCH',
        body: JSON.stringify(input),
        headers: { 'Content-Type': 'application/json' }
      }),
    listAudit: (query: string) => request<AuditPage>(`/admin/audit?${query}`),
    auditFacets: () => request<AuditFacets>('/admin/audit/facets'),
    listSettings: () => request<SettingsList>('/admin/settings'),
    updateSetting: (key: string, value: unknown) =>
      request<Setting>(`/admin/settings/${encodeURIComponent(key)}`, {
        method: 'PUT',
        body: JSON.stringify({ value }),
        headers: { 'Content-Type': 'application/json' }
      }),
    resetSetting: (key: string) => request<Setting>(`/admin/settings/${encodeURIComponent(key)}`, { method: 'DELETE' }),
    telegramStatus: () => request<TelegramStatus>('/admin/telegram/status'),
    publicFlags: () => request<PublicFlags>('/flags', undefined, { retryOnExpiry: false }),
    listAdminFlags: () => request<AdminFlagList>('/admin/flags'),
    updateFlag: (key: string, enabled: boolean) =>
      request<AdminFlag>(`/admin/flags/${encodeURIComponent(key)}`, {
        method: 'PUT',
        body: JSON.stringify({ enabled }),
        headers: { 'Content-Type': 'application/json' }
      }),
    resetFlag: (key: string) => request<AdminFlag>(`/admin/flags/${encodeURIComponent(key)}`, { method: 'DELETE' }),
    listStaff: () => request<StaffList>('/admin/staff'),
    createStaff: (input: StaffCreateInput) => postJson<StaffMember>('/admin/staff', input),
    setStaffRoles: (id: string, roles: Role[]) =>
      request<StaffMember>(`/admin/staff/${encodeURIComponent(id)}/roles`, {
        method: 'PUT',
        body: JSON.stringify({ roles }),
        headers: { 'Content-Type': 'application/json' }
      }),
    resetStaffPassword: (id: string, password: string) =>
      postJson<StaffMember>(`/admin/staff/${encodeURIComponent(id)}/password`, { password }),
    setStaffActive: (id: string, active: boolean) =>
      postJson<StaffMember>(`/admin/staff/${encodeURIComponent(id)}/${active ? 'activate' : 'deactivate'}`, {}),
    startImpersonation: (id: string) => postJson<StaffMember>(`/admin/impersonate/${encodeURIComponent(id)}`, {}),
    devAvailable: () => request<DevAvailability>('/admin/dev/available'),
    devSummary: () => request<DevSummary>('/admin/dev/summary'),
    devHealth: () => request<DevHealth>('/admin/dev/health'),
    stopImpersonation: () => request<void>('/admin/impersonate/stop', { method: 'POST' }),
    setOnSessionLost: (handler: (() => void) | undefined) => {
      onSessionLost = handler
    },
    setOnImpersonationEnded: (handler: (() => void) | undefined) => {
      onImpersonationEnded = handler
    }
  }
}

export type ApiClient = ReturnType<typeof createApiClient>

export const api: ApiClient = createApiClient()
