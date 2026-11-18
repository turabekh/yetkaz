import type { ApiErrorBody, FieldErrors } from './types'

export class ApiError extends Error {
  readonly fields: FieldErrors | null
  readonly body: unknown

  constructor(
    readonly code: string,
    readonly status: number,
    message: string = code,
    fields: FieldErrors | null = null,
    body: unknown = null
  ) {
    super(message)
    this.name = 'ApiError'
    this.fields = fields
    this.body = body
  }
}

function isFieldErrors(value: unknown): value is FieldErrors {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value) &&
    Object.values(value).every((entry) => typeof entry === 'string')
  )
}

export function parseErrorBody(body: unknown): ApiErrorBody | null {
  if (typeof body !== 'object' || body === null) return null
  const record = body as Record<string, unknown>
  if (typeof record.code !== 'string' || record.code === '') return null
  return {
    code: record.code,
    message: typeof record.message === 'string' ? record.message : record.code,
    fields: isFieldErrors(record.fields) ? record.fields : null
  }
}

export function apiErrorFromResponse(status: number, body: unknown): ApiError {
  const parsed = parseErrorBody(body)
  if (parsed) return new ApiError(parsed.code, status, parsed.message, parsed.fields, body)
  return new ApiError(status >= 500 ? 'internal' : `http.${status}`, status)
}

export function networkError(): ApiError {
  return new ApiError('network', 0)
}
