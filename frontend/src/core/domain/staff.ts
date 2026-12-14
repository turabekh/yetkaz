import { roles, type Role, type StaffMember } from '../api/types'

export const minPasswordLength = 12

export function isOwner(actorRoles: readonly string[] | null): boolean {
  return actorRoles?.includes('owner') === true
}

export function assignableRoles(actorRoles: readonly string[] | null): Role[] {
  return isOwner(actorRoles) ? [...roles] : roles.filter((role) => role !== 'owner')
}

export function canManage(actorRoles: readonly string[] | null, target: StaffMember): boolean {
  if (isOwner(actorRoles)) return true
  return actorRoles?.includes('admin') === true && !target.roles.includes('owner')
}

export function orderRoles(selected: readonly Role[]): Role[] {
  return roles.filter((role) => selected.includes(role))
}

export interface ImpersonationActor {
  id: string | null
  roles: readonly string[] | null
  impersonating: boolean
}

export function canImpersonate(actor: ImpersonationActor, target: StaffMember): boolean {
  if (actor.impersonating || !target.active || target.id === actor.id) return false
  return canManage(actor.roles, target)
}

export const allRounderRoles: readonly Role[] = ['operator', 'picker', 'courier', 'cashier']

export function withAllRounder(selected: readonly Role[], assignable: readonly Role[]): Role[] {
  const added = allRounderRoles.filter((role) => assignable.includes(role) && !selected.includes(role))
  return [...selected, ...added]
}
