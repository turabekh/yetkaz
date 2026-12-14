import { customerRole, type Role, type SessionRole } from '../api/types'

export type Area = 'public' | 'staff' | 'admin' | 'account'

export const areaRoles: Record<Exclude<Area, 'public'>, readonly SessionRole[]> = {
  staff: ['owner', 'admin', 'operator', 'picker', 'courier', 'cashier'],
  admin: ['owner', 'admin'],
  account: [customerRole]
}

export const loginPath = '/login'
export const customerSignInPath = '/account/sign-in'
export const customerRegisterPath = '/account/register'
export const accountPath = '/account'
export const addressesPath = '/account/addresses'
export const newAddressPath = '/account/addresses/new'
export const ordersListPath = '/orders'
export const checkoutPath = '/checkout'
export const forbiddenPath = '/forbidden'

export function signInPathFor(area: Area): string {
  return area === 'account' ? customerSignInPath : loginPath
}

export function isCustomer(userRoles: readonly string[] | null): boolean {
  return Array.isArray(userRoles) && userRoles.includes(customerRole)
}

function isAuthPage(value: string, path: string): boolean {
  return value === path || value.startsWith(`${path}?`) || value.startsWith(`${path}/`)
}

export type AccessDecision =
  | { kind: 'allow' }
  | { kind: 'login'; next: string }
  | { kind: 'forbidden' }

export function canEnter(area: Area, userRoles: readonly string[]): boolean {
  if (area === 'public') return true
  return areaRoles[area].some((role) => userRoles.includes(role))
}

export function decideAccess(area: Area, fullPath: string, userRoles: readonly string[] | null): AccessDecision {
  if (area === 'public') return { kind: 'allow' }
  if (userRoles === null) return { kind: 'login', next: fullPath }
  return canEnter(area, userRoles) ? { kind: 'allow' } : { kind: 'forbidden' }
}

export function homeFor(userRoles: readonly string[]): string {
  if (canEnter('admin', userRoles)) return '/admin'
  if (canEnter('staff', userRoles)) return '/staff'
  return '/'
}

export function safeNext(next: unknown): string | null {
  const value = Array.isArray(next) ? next[0] : next
  if (typeof value !== 'string' || value === '') return null
  if (!value.startsWith('/') || value.startsWith('//') || value.startsWith('/\\')) return null
  if (value.includes('\\') || [...value].some((char) => char.charCodeAt(0) < 32)) return null
  if ([loginPath, customerSignInPath, customerRegisterPath].some((path) => isAuthPage(value, path))) return null
  return value
}

export function landingAfterLogin(next: unknown, userRoles: readonly string[]): string {
  return safeNext(next) ?? homeFor(userRoles)
}

export const sellRoles: readonly Role[] = ['cashier', 'admin', 'owner']
export const pickRoles: readonly Role[] = ['picker', 'operator', 'owner', 'admin']
export const voidRoles: readonly Role[] = ['admin', 'owner']
export const dashboardRoles: readonly Role[] = ['owner', 'admin']
export const courierRoles: readonly Role[] = ['courier', 'picker', 'operator', 'owner', 'admin']

export function hasAnyRole(userRoles: readonly string[] | null, required: readonly Role[] | undefined): boolean {
  if (!required) return true
  return userRoles !== null && required.some((role) => userRoles.includes(role))
}

export function customerLanding(next: unknown): string {
  const value = safeNext(next)
  if (value === null || isAuthPage(value, '/staff') || isAuthPage(value, '/admin')) return '/'
  return value
}
export const chatRoles: readonly Role[] = ['owner', 'admin', 'operator', 'picker', 'courier']
export const operationsRoles: readonly Role[] = ['operator', 'owner', 'admin']
