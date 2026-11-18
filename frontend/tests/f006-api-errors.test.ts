import { describe, expect, it } from 'vitest'
import { ApiError, createApiClient } from '../src/core/api/client'
import { apiErrorFromResponse } from '../src/core/api/errors'
import { errorKey, fieldErrorKey, translateError, translateFieldErrors } from '../src/core/i18n/errors'
import { messages, type Locale } from '../src/core/i18n'
import { hasMessage } from '../src/core/i18n/keys'

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function translatorFor(locale: Locale) {
  return (key: string): string => {
    const value = key.split('.').reduce<unknown>((acc, part) => (acc as Record<string, unknown>)[part], messages[locale])
    if (typeof value !== 'string') throw new Error(`missing ${key}`)
    return value
  }
}

describe('api error mapping', () => {
  it('keeps code, message and fields from the error body', async () => {
    const body = { code: 'validation.failed', message: 'Invalid', fields: { 'body.name': 'missing' } }
    const client = createApiClient(async () => jsonResponse(body, 422))

    const error = await client.getHealth().catch((e: unknown) => e)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ code: 'validation.failed', status: 422, message: 'Invalid', fields: { 'body.name': 'missing' } })
  })

  it.each([
    [404, { detail: 'Not Found' }, 'http.404'],
    [400, 'oops', 'http.400'],
    [500, null, 'internal'],
    [503, { code: 5 }, 'internal']
  ])('maps status %i with a body outside the shape to %s', (status, body, code) => {
    expect(apiErrorFromResponse(status, body)).toMatchObject({ code, status, fields: null })
  })

  it('drops fields that are not a map of strings', () => {
    expect(apiErrorFromResponse(422, { code: 'validation.failed', message: 'x', fields: { a: 1 } }).fields).toBeNull()
  })
})

describe('translating errors by code', () => {
  const backendCodes = ['not_found', 'conflict', 'forbidden', 'unauthorized', 'validation.failed', 'domain.error', 'internal', 'network', 'unknown']

  it.each(backendCodes)('has a message for %s in every catalogue', (code) => {
    for (const locale of ['uz', 'ru', 'en'] as const) {
      expect(hasMessage(messages[locale], `errors.${code}`)).toBe(true)
    }
    expect(errorKey(code)).toBe(`errors.${code}`)
  })

  it.each(['http.405', 'http.418', 'something.new', 'validation', 'field', ''])('falls back to errors.unknown for %j', (code) => {
    expect(errorKey(code)).toBe('errors.unknown')
  })

  it('translates an ApiError in the requested language', () => {
    const error = new ApiError('not_found', 404)
    expect(translateError(translatorFor('uz'), error)).toBe(messages.uz.errors.not_found)
    expect(translateError(translatorFor('ru'), error)).toBe(messages.ru.errors.not_found)
  })

  it('translates a non-ApiError as unknown', () => {
    expect(translateError(translatorFor('en'), new TypeError('boom'))).toBe(messages.en.errors.unknown)
  })

  it('translates field codes and falls back to invalid', () => {
    expect(fieldErrorKey('missing')).toBe('errors.field.missing')
    expect(translateFieldErrors(translatorFor('ru'), { 'body.name': 'missing', 'lines.0.qty': 'weird_type' })).toEqual({
      'body.name': messages.ru.errors.field.missing,
      'lines.0.qty': messages.ru.errors.field.invalid
    })
    expect(translateFieldErrors(translatorFor('ru'), null)).toEqual({})
  })
})
