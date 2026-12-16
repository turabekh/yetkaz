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
export const customerRole = 'customer'
export type SessionRole = Role | typeof customerRole

export interface Impersonator {
  id: string
  username: string | null
}

export type CustomerLocale = 'uz' | 'ru'

export interface CustomerRegisterInput {
  phone: string
  password: string
  full_name: string
  locale: CustomerLocale
}

export interface CustomerLoginInput {
  phone: string
  password: string
}

export interface ProfileUpdateInput {
  full_name?: string
  locale?: CustomerLocale
}

export interface Me {
  id: string
  store_id: string
  username: string | null
  phone?: string | null
  full_name?: string | null
  roles: string[]
  locale: string
  impersonator?: Impersonator | null
  telegram_linked?: boolean
}

export interface TelegramLinkCode {
  code: string
  expires_at: string
  deep_link: string | null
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
  'notifications',
  'payments',
  'auth',
  'system'
] as const

export type SettingType = 'int' | 'decimal' | 'bool' | 'str' | 'enum' | 'text' | 'json'

export type SettingScope = 'platform' | 'shop'
export type SettingSource = 'shop' | 'environment' | 'none'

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
  scope: SettingScope
  source: SettingSource
  hint: string | null
  updated_by: string | null
  updated_by_username: string | null
  updated_at: string | null
}

export interface TelegramStatus {
  token_set: boolean
  source: SettingSource
  bot_username: string | null
  webhook: 'ok' | 'pending' | 'error' | 'not_configured'
  webhook_url: string | null
  last_error: string | null
  checked_at: string | null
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

export interface DevAvailability {
  available: boolean
}

export interface DevPhase {
  id: number
  name: string
  total: number
  done: number
  in_progress: number
  blocked: number
  todo: number
}

export interface DevAcceptanceLine {
  text: string
  done: boolean
}

export interface DevCurrentFeature {
  id: string
  title: string
  phase: number | null
  started_at: string | null
  acceptance: DevAcceptanceLine[]
  next_step: string
}

export interface DevQuestion {
  id: string
  title: string
  feature_id: string | null
  text: string
}

export interface DevBlockedFeature {
  id: string
  title: string
  phase: number | null
  blocked_at: string | null
  questions: DevQuestion[]
}

export interface DevHistoryEntry {
  id: string
  title: string
  started_at: string | null
  finished_at: string | null
  duration_secs: number | null
  commit: string | null
}

export type DevRunOutcome = 'stopped' | 'cut_off' | 'lost' | 'running'

export interface DevRun {
  id: string
  type: string
  started_at: string | null
  secs: number | null
  calls: number | null
  outcome: DevRunOutcome
}

export interface DevRunTotals {
  type: string
  runs: number
  secs: number
  calls: number
  cut_off: number
  lost: number
  running: number
}

export interface DevVerify {
  ok: boolean
  at: string | null
  age_secs: number | null
}

export interface DevLearningSection {
  title: string
  items: string[]
}

export interface DevNamedEntry {
  name: string
  description: string
}

export interface DevSummary {
  phases: DevPhase[]
  total: number
  done: number
  current: DevCurrentFeature | null
  blocked: DevBlockedFeature[]
  questions: DevQuestion[]
  history: DevHistoryEntry[]
  runs: DevRun[]
  totals: DevRunTotals[]
  verify: DevVerify | null
  learnings: DevLearningSection[]
  changelog: string[]
  config: Record<string, unknown>
  agents: DevNamedEntry[]
  skills: DevNamedEntry[]
  problems: string[]
}

export interface DevHealth {
  app_env: string
  database: { ok: boolean; latency_ms: number | null; error: string | null }
  worker_status: string
  worker_last_seen: string | null
  queue_depth: number | null
  adapters: { port: string; adapter: string }[]
  secrets: { key: string; label: string; env_var: string; is_set: boolean; state?: 'missing' | 'set' | 'usable' | 'malformed' }[]
}
