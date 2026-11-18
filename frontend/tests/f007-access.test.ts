import { describe, expect, it } from 'vitest'
import { decideAccess, homeFor, landingAfterLogin, safeNext, type Area } from '../src/core/auth/access'
import { roles } from '../src/core/api/types'

const expected: Record<string, Record<Area, 'allow' | 'forbidden'>> = {
  owner: { public: 'allow', staff: 'allow', admin: 'allow', account: 'forbidden' },
  admin: { public: 'allow', staff: 'allow', admin: 'allow', account: 'forbidden' },
  operator: { public: 'allow', staff: 'allow', admin: 'forbidden', account: 'forbidden' },
  picker: { public: 'allow', staff: 'allow', admin: 'forbidden', account: 'forbidden' },
  courier: { public: 'allow', staff: 'allow', admin: 'forbidden', account: 'forbidden' },
  cashier: { public: 'allow', staff: 'allow', admin: 'forbidden', account: 'forbidden' },
  customer: { public: 'allow', staff: 'forbidden', admin: 'forbidden', account: 'allow' }
}

describe('access decisions', () => {
  it.each([...roles, 'customer'].flatMap((role) => (['public', 'staff', 'admin', 'account'] as const).map((area) => [role, area] as const)))(
    '%s entering %s',
    (role, area) => {
      expect(decideAccess(area, '/x', [role]).kind).toBe(expected[role]?.[area])
    }
  )

  it.each(['staff', 'admin'] as const)('signed out on %s goes to login with next', (area) => {
    expect(decideAccess(area, '/admin/dev/components?tab=1', null)).toEqual({
      kind: 'login',
      next: '/admin/dev/components?tab=1'
    })
  })

  it('signed out may browse the customer area', () => {
    expect(decideAccess('public', '/', null)).toEqual({ kind: 'allow' })
  })

  it('a user with no known role is forbidden from staff', () => {
    expect(decideAccess('staff', '/staff', [])).toEqual({ kind: 'forbidden' })
  })

  it('any matching role among several is enough', () => {
    expect(decideAccess('admin', '/admin', ['picker', 'admin']).kind).toBe('allow')
  })
})

describe('next parameter', () => {
  it.each([
    ['/admin', '/admin'],
    ['/staff?x=1#y', '/staff?x=1#y'],
    [['/staff', '/admin'], '/staff'],
    ['//evil.example', null],
    ['/\\evil.example', null],
    ['https://evil.example/admin', null],
    ['javascript:alert(1)', null],
    ['admin', null],
    ['', null],
    [undefined, null],
    [42, null],
    ['/login', null],
    ['/login?next=/admin', null],
    ['/sta\nff', null]
  ])('%j -> %j', (input, output) => {
    expect(safeNext(input)).toBe(output)
  })

  it.each([
    [['owner'], '/admin'],
    [['admin'], '/admin'],
    [['operator'], '/staff'],
    [['picker'], '/staff'],
    [['courier', 'cashier'], '/staff'],
    [[], '/']
  ])('default landing for %j is %s', (userRoles, home) => {
    expect(homeFor(userRoles)).toBe(home)
    expect(landingAfterLogin('//evil.example', userRoles)).toBe(home)
  })

  it('a safe next wins over the default', () => {
    expect(landingAfterLogin('/staff', ['owner'])).toBe('/staff')
  })
})
