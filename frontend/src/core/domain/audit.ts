import type { AuditEntry, AuditFilters } from '../api/types'

export const auditPageSize = 50

export function emptyAuditFilters(): AuditFilters {
  return { actorId: null, action: null, entity: null, dateFrom: null, dateTo: null }
}

export function auditQuery(filters: AuditFilters, cursor: string | null = null, limit = auditPageSize): string {
  const params = new URLSearchParams()
  const pairs: [string, string | null][] = [
    ['actor_id', filters.actorId],
    ['action', filters.action],
    ['entity', filters.entity],
    ['date_from', filters.dateFrom],
    ['date_to', filters.dateTo],
    ['cursor', cursor]
  ]
  for (const [name, value] of pairs) if (value) params.set(name, value)
  params.set('limit', String(limit))
  return params.toString()
}

export interface AuditSummary {
  key: string
  params: Record<string, string>
}

const loginFailedReasons = ['unknown_user', 'wrong_password', 'inactive']

function textOf(snapshot: Record<string, unknown> | null, key: string): string | null {
  const value = snapshot?.[key]
  return typeof value === 'string' && value !== '' ? value : null
}

export function auditSummary(entry: AuditEntry): AuditSummary | null {
  const username = textOf(entry.after, 'username') ?? textOf(entry.before, 'username')
  if (entry.action === 'auth.login' && username) return { key: 'audit.summary.login', params: { username } }
  if (entry.action === 'auth.login_failed' && username) {
    const reason = textOf(entry.after, 'reason')
    const known = reason !== null && loginFailedReasons.includes(reason) ? reason : 'other'
    return { key: `audit.summary.loginFailed.${known}`, params: { username } }
  }
  if (entry.action === 'auth.logout') return { key: 'audit.summary.logout', params: {} }
  if (username) return { key: 'audit.summary.subject', params: { name: username } }
  if (entry.entity_id) return { key: 'audit.summary.entityId', params: { id: entry.entity_id } }
  return null
}

const dateLocales: Record<string, string> = { uz: 'uz-Latn-UZ', ru: 'ru-RU', en: 'en-GB' }

export const storeTimeZone = 'Asia/Tashkent'

export function formatAuditTime(iso: string, locale: string, timeZone: string = storeTimeZone): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat(dateLocales[locale] ?? 'en-GB', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
    timeZone
  }).format(date)
}
