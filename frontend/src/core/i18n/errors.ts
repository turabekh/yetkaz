import { ApiError } from '../api/errors'
import type { FieldErrors } from '../api/types'
import { hasMessage } from './keys'
import en from './en'

export type Translate = (key: string) => string

export function errorCodeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : 'unknown'
}

export function errorKey(code: string): string {
  const key = `errors.${code}`
  return hasMessage(en, key) ? key : 'errors.unknown'
}

export function fieldErrorKey(code: string): string {
  const key = `errors.field.${code}`
  return hasMessage(en, key) ? key : 'errors.field.invalid'
}

export function translateErrorCode(t: Translate, code: string): string {
  return t(errorKey(code))
}

export function translateError(t: Translate, error: unknown): string {
  return translateErrorCode(t, errorCodeOf(error))
}

export function translateFieldErrors(t: Translate, fields: FieldErrors | null): FieldErrors {
  if (!fields) return {}
  return Object.fromEntries(Object.entries(fields).map(([path, code]) => [path, t(fieldErrorKey(code))]))
}

export function customerErrorKey(code: string): string {
  if (code === 'auth.invalid_credentials') return 'errors.account.invalid_credentials'
  return errorKey(code)
}
