export type NotFoundOption = 'out' | 'substitute'

export function notFoundOptions(policy: string | null | undefined): NotFoundOption[] {
  return policy === 'no_substitute' ? ['out'] : ['out', 'substitute']
}

export function isClosedLine(status: string): boolean {
  return status === 'out' || status === 'substituted'
}

export interface GroupedItem<T> {
  item: T
  substitute: T | null
}

export function groupSubstitutes<T extends { id?: string; substitute_for?: string | null }>(items: readonly T[]): GroupedItem<T>[] {
  const byOriginal = new Map<string, T>()
  for (const item of items) if (item.substitute_for) byOriginal.set(item.substitute_for, item)
  return items.filter((item) => !item.substitute_for || !items.some((other) => other.id === item.substitute_for)).map((item) => ({ item, substitute: (item.id && byOriginal.get(item.id)) || null }))
}
