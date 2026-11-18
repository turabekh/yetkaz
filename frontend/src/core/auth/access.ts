import type { Role } from '../api/types'

export type Area = 'public' | 'staff' | 'admin'

export const areaRoles: Record<Exclude<Area, 'public'>, readonly Role[]> = {
  staff: ['owner', 'admin', 'operator', 'picker', 'courier', 'cashier'],
  admin: ['owner', 'admin']
}

export const loginPath = '/login'
export const forbiddenPath = '/forbidden'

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
  if (value === loginPath || value.startsWith(`${loginPath}?`) || value.startsWith(`${loginPath}/`)) return null
  return value
}

export function landingAfterLogin(next: unknown, userRoles: readonly string[]): string {
  return safeNext(next) ?? homeFor(userRoles)
}

export const sellRoles: readonly Role[] = ['cashier', 'admin', 'owner']
export const voidRoles: readonly Role[] = ['admin', 'owner']

export function hasAnyRole(userRoles: readonly string[] | null, required: readonly Role[] | undefined): boolean {
  if (!required) return true
  return userRoles !== null && required.some((role) => userRoles.includes(role))
}
