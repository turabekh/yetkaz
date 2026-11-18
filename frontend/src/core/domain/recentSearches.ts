import type { KeyValueStorage } from '../storage'

export const recentSearchesKey = 'yetkaz.recentSearches.customer'
export const recentSearchesLimit = 8
export const searchMinLength = 2

const apostrophes = /['`‘’ʻʼ´]/g
const alphanumeric = /[\p{L}\p{N}]/gu

export function isSearchable(text: string): boolean {
  return (text.replace(apostrophes, '').match(alphanumeric)?.length ?? 0) >= searchMinLength
}

export function addRecent(list: readonly string[], query: string): string[] {
  const trimmed = query.trim()
  if (!trimmed) return [...list]
  const key = trimmed.toLocaleLowerCase()
  return [trimmed, ...list.filter((item) => !key.startsWith(item.toLocaleLowerCase()))].slice(0, recentSearchesLimit)
}

export function readRecent(storage: KeyValueStorage): string[] {
  try {
    const raw = storage.read(recentSearchesKey)
    if (!raw) return []
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.filter((item): item is string => typeof item === 'string' && item.trim() !== '').slice(0, recentSearchesLimit)
  } catch {
    return []
  }
}

export function writeRecent(storage: KeyValueStorage, list: readonly string[]): void {
  try {
    storage.write(recentSearchesKey, JSON.stringify(list))
  } catch {
    return
  }
}
