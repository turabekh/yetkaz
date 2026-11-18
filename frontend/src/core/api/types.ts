export interface Health {
  status: string
  version: string
}

export type FieldErrors = Record<string, string>

export interface ApiErrorBody {
  code: string
  message: string
  fields: FieldErrors | null
}

export const roles = ['owner', 'admin', 'operator', 'picker', 'courier', 'cashier'] as const
export type Role = (typeof roles)[number]

export interface Me {
  id: string
  store_id: string
  username: string
  roles: string[]
  locale: string
}

export interface LoginInput {
  username: string
  password: string
}

export type Snapshot = Record<string, unknown>

export interface AuditEntry {
  id: string
  created_at: string
  actor_id: string | null
  actor_username: string | null
  impersonator_id: string | null
  impersonator_username: string | null
  action: string
  entity: string
  entity_id: string | null
  before: Snapshot | null
  after: Snapshot | null
  ip: string | null
}

export interface AuditPage {
  items: AuditEntry[]
  next_cursor: string | null
}

export interface AuditActor {
  id: string
  username: string
}

export interface AuditFacets {
  actions: string[]
  entities: string[]
  actors: AuditActor[]
}

export interface AuditFilters {
  actorId: string | null
  action: string | null
  entity: string | null
  dateFrom: string | null
  dateTo: string | null
}
