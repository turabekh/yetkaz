import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { canonicalPhone, caretAfterDigits, formatNational, formatPhone, isCompleteNational, nationalDigits, phoneToSend, remainingDigits } from '../src/core/domain/phone'
import { customerLanding, homeFor, landingAfterLogin, safeNext } from '../src/core/auth/access'
import { customerErrorKey } from '../src/core/i18n/errors'
import { messages } from '../src/core/i18n'
import { hasMessage } from '../src/core/i18n/keys'
import { createApiClient } from '../src/core/api/client'
import { roles } from '../src/core/api/types'
import { useSessionStore } from '../src/core/stores/session'

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

const customerMe = { id: 'c1', store_id: 's1', username: null, phone: '+998901234567', full_name: 'Zara', roles: ['customer'], locale: 'ru', impersonator: null }

describe('phone formatting', () => {
  it.each([
    ['901234567', '90 123 45 67'],
    ['90 123-45-67', '90 123 45 67'],
    ['+998901234567', '90 123 45 67'],
    ['998901234567', '90 123 45 67'],
    ['9012', '90 12'],
    ['90123456789', '90 123 45 67'],
    ['0901234567', '90 123 45 67'],
    ['00998901234567', '90 123 45 67'],
    ['+998 90 12', '90 12'],
    ['9981234567', '99 812 34 56'],
    ['998123456', '99 812 34 56'],
    ['', '']
  ])('formats %s as %s', (raw, formatted) => {
    expect(formatNational(raw)).toBe(formatted)
  })

  it('builds the canonical phone and the display form', () => {
    expect(canonicalPhone('90 123 45 67')).toBe('+998901234567')
    expect(nationalDigits('(90) 123.45.67')).toBe('901234567')
    expect(formatPhone('+998901234567')).toBe('+998 90 123 45 67')
    expect(formatPhone(null)).toBe('')
  })

  it.each([
    ['90 123 45 67', true],
    ['90 123 45 6', false],
    ['01 234 56 78', false],
    ['0901234567', true],
    ['9012345678', true],
    ['+998 90 123 45 67', true]
  ])('%s complete is %s', (raw, complete) => {
    expect(isCompleteNational(raw)).toBe(complete)
  })

  it('counts the digits still missing and places the caret after an edit in the middle', () => {
    expect(remainingDigits('')).toBe(9)
    expect(remainingDigits('90 123')).toBe(4)
    expect(remainingDigits('+998 90 123 45 67')).toBe(0)
    expect(caretAfterDigits('90 123 45 67', 0)).toBe(0)
    expect(caretAfterDigits('90 123 45 67', 2)).toBe(2)
    expect(caretAfterDigits('90 123 45 67', 3)).toBe(4)
    expect(caretAfterDigits('90 12', 9)).toBe(5)
  })

  it('sends a complete number in the canonical form and leaves an unfinished one as typed', () => {
    expect(phoneToSend('90 111 22 33')).toBe('+998901112233')
    expect(phoneToSend(' 12 ')).toBe('12')
  })

  it.each([
    ['logout', async (session: ReturnType<typeof useSessionStore>) => session.logout(createApiClient(vi.fn(async () => new Response(null, { status: 204 }))))],
    ['sessionLost', async (session: ReturnType<typeof useSessionStore>) => { session.sessionLost() }],
    ['loginCustomer', async (session: ReturnType<typeof useSessionStore>) => { await session.loginCustomer({ phone: '901234567', password: 'long-enough' }, createApiClient(vi.fn(async () => json(customerMe)))) }],
    ['registerCustomer', async (session: ReturnType<typeof useSessionStore>) => { await session.registerCustomer({ phone: '901234567', password: 'long-enough', full_name: 'Sam', locale: 'uz' }, createApiClient(vi.fn(async () => json(customerMe, 201)))) }]
  ])('%s clears profile and impersonation messages', async (_name, act) => {
    setActivePinia(createPinia())
    const session = useSessionStore()
    session.$patch({ profileError: 'validation.failed', profilePending: true, impersonationError: 'x', impersonationNotice: 'impersonation.ended' })
    await act(session)
    expect(session.profileError).toBeNull()
    expect(session.profilePending).toBe(false)
    expect(session.impersonationError).toBeNull()
    expect(session.impersonationNotice).toBeNull()
  })
})

describe('customer landing', () => {
  it('sends customers to the shop or a safe customer next', () => {
    expect(homeFor(['customer'])).toBe('/')
    expect(landingAfterLogin(undefined, ['customer'])).toBe('/')
    expect(customerLanding('/account')).toBe('/account')
    expect(customerLanding('/admin/staff')).toBe('/')
    expect(customerLanding('/staff')).toBe('/')
    expect(customerLanding('//evil.example')).toBe('/')
    expect(customerLanding('/account/sign-in')).toBe('/')
    expect(safeNext('/account/register?next=/')).toBeNull()
  })

  it('never offers customer as a staff role', () => {
    expect(roles).not.toContain('customer')
  })
})

describe('customer error translation', () => {
  it.each([
    ['account.phone_taken', 'errors.account.phone_taken'],
    ['account.phone_invalid', 'errors.account.phone_invalid'],
    ['account.password_weak', 'errors.account.password_weak'],
    ['auth.invalid_credentials', 'errors.account.invalid_credentials'],
    ['auth.too_many_attempts', 'errors.auth.too_many_attempts'],
    ['something.else', 'errors.unknown']
  ])('%s maps to %s in every catalogue', (code, key) => {
    expect(customerErrorKey(code)).toBe(key)
    for (const catalogue of Object.values(messages)) expect(hasMessage(catalogue, key)).toBe(true)
  })
})

describe('session store customer actions', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => vi.unstubAllGlobals())

  it('registers with the canonical phone and signs in', async () => {
    const fetchFn = vi.fn(async () => json(customerMe, 201))
    const session = useSessionStore()
    const ok = await session.registerCustomer(
      { phone: '90 123 45 67', password: 'long-enough', full_name: '  Zara ', locale: 'ru' },
      createApiClient(fetchFn)
    )
    expect(ok).toBe(true)
    expect(session.status).toBe('signed_in')
    expect(session.roles).toEqual(['customer'])
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/auth/customer/register')
    expect(JSON.parse(String(init.body))).toEqual({ phone: '+998901234567', password: 'long-enough', full_name: 'Zara', locale: 'ru' })
  })

  it('signs in with the canonical phone', async () => {
    const fetchFn = vi.fn(async () => json(customerMe))
    const session = useSessionStore()
    await session.loginCustomer({ phone: '90 123 45 67', password: 'long-enough' }, createApiClient(fetchFn))
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/auth/customer/login')
    expect(JSON.parse(String(init.body))).toEqual({ phone: '+998901234567', password: 'long-enough' })
  })

  it('stays signed out and keeps the code after a refused sign-in', async () => {
    const fetchFn = vi.fn(async () => json({ code: 'auth.too_many_attempts', message: 'x', fields: null }, 429))
    const session = useSessionStore()
    const ok = await session.loginCustomer({ phone: '901234567', password: 'x' }, createApiClient(fetchFn))
    expect(ok).toBe(false)
    expect(session.status).not.toBe('signed_in')
    expect(session.errorCode).toBe('auth.too_many_attempts')
  })

  it('patches the profile and keeps the old profile on failure', async () => {
    const session = useSessionStore()
    session.me = { ...customerMe }
    session.status = 'signed_in'
    const fetchFn = vi.fn(async () => json({ ...customerMe, locale: 'uz', full_name: 'Zara A' }))
    expect(await session.updateProfile({ full_name: 'Zara A', locale: 'uz' }, createApiClient(fetchFn))).toBe(true)
    const [url, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/auth/me/profile')
    expect(init.method).toBe('PATCH')
    expect(session.me?.locale).toBe('uz')

    const failing = vi.fn(async () => json({ code: 'validation.failed', message: 'x', fields: null }, 422))
    expect(await session.updateProfile({ locale: 'ru' }, createApiClient(failing))).toBe(false)
    expect(session.me?.locale).toBe('uz')
    expect(session.profileError).toBe('validation.failed')
  })
})
