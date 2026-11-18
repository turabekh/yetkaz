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

export interface Impersonator {
  id: string
  username: string
}

export interface Me {
  id: string
  store_id: string
  username: string
  roles: string[]
  locale: string
  impersonator?: Impersonator | null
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

export const settingGroups = [
  'store',
  'orders',
  'delivery',
  'picking',
  'inventory',
  'voice',
  'telegram',
  'payments',
  'auth',
  'system'
] as const

export type SettingType = 'int' | 'decimal' | 'bool' | 'str' | 'enum' | 'text' | 'json'

export interface Setting {
  key: string
  group: string
  type: SettingType
  label: string
  description: string
  default: unknown
  value: unknown
  min: number | string | null
  max: number | string | null
  options: string[]
  secret: boolean
  env_var: string | null
  read_only: boolean
  is_set: boolean
  overridden: boolean
  updated_by: string | null
  updated_by_username: string | null
  updated_at: string | null
}

export interface SettingsList {
  items: Setting[]
}

export interface PublicFlags {
  flags: Record<string, boolean>
}

export interface AdminFlag {
  key: string
  label: string
  description: string
  default: boolean
  enabled: boolean
  overridden: boolean
  updated_by: string | null
  updated_by_username: string | null
  updated_at: string | null
}

export interface AdminFlagList {
  items: AdminFlag[]
}

export const staffLocales = ['uz', 'ru'] as const
export type StaffLocale = (typeof staffLocales)[number]

export interface StaffMember {
  id: string
  username: string
  roles: Role[]
  active: boolean
  locale: StaffLocale
  created_at: string
  updated_at: string
}

export interface StaffList {
  items: StaffMember[]
}

export interface StaffCreateInput {
  username: string
  password: string
  roles: Role[]
  locale: StaffLocale
}
