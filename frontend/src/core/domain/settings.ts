import { settingGroups, type Setting, type SettingType } from '../api/types'

export type ParseResult = { ok: true; value: unknown } | { ok: false; reason: string }

const integerPattern = /^-?\d+$/
const decimalPattern = /^-?\d+(\.\d+)?$/

export function draftOf(type: SettingType, value: unknown): string {
  if (value === null || value === undefined) return ''
  if (type === 'json') return JSON.stringify(value, null, 2)
  if (typeof value === 'string') return value
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return JSON.stringify(value)
}

export function parseDraft(type: SettingType, draft: string): ParseResult {
  const text = draft.trim()
  switch (type) {
    case 'int': {
      if (!integerPattern.test(text)) return { ok: false, reason: 'invalid_type' }
      const value = Number(text)
      return Number.isSafeInteger(value) ? { ok: true, value } : { ok: false, reason: 'out_of_range' }
    }
    case 'decimal': {
      const normalised = text.replace(',', '.')
      return decimalPattern.test(normalised) ? { ok: true, value: normalised } : { ok: false, reason: 'invalid_type' }
    }
    case 'bool':
      if (text === 'true') return { ok: true, value: true }
      if (text === 'false') return { ok: true, value: false }
      return { ok: false, reason: 'invalid_type' }
    case 'json':
      try {
        return { ok: true, value: JSON.parse(text) as unknown }
      } catch {
        return { ok: false, reason: 'invalid_json' }
      }
    default:
      return { ok: true, value: draft }
  }
}

export function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

export function isDirty(setting: Setting, draft: string): boolean {
  const parsed = parseDraft(setting.type, draft)
  return parsed.ok ? !sameValue(parsed.value, setting.value) : draft !== draftOf(setting.type, setting.value)
}

function normalise(text: string): string {
  return text.toLowerCase().replace(/[ʻʼ‘’'`]/g, '')
}

export function matchesSearch(setting: Setting, query: string): boolean {
  const needle = normalise(query.trim())
  if (needle === '') return true
  return [setting.key, setting.label, setting.description].some((field) => normalise(field).includes(needle))
}

export interface SettingSection {
  group: string
  items: Setting[]
}

function groupRank(group: string): number {
  const order: readonly string[] = settingGroups
  return order.includes(group) ? order.indexOf(group) : order.length
}

export function groupSettings(items: readonly Setting[]): SettingSection[] {
  const groups = [...new Set(items.map((item) => item.group))].sort((a, b) => groupRank(a) - groupRank(b))
  return groups.map((group) => ({ group, items: items.filter((item) => item.group === group) }))
}

export function displayValue(value: unknown): string {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'string') return value === '' ? '""' : value
  return JSON.stringify(value)
}
