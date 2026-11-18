export type Catalogue = { readonly [key: string]: string | Catalogue }

export function keysOf(catalogue: Catalogue, prefix = ''): string[] {
  return Object.entries(catalogue).flatMap(([key, child]) =>
    typeof child === 'string' ? [`${prefix}${key}`] : keysOf(child, `${prefix}${key}.`)
  )
}

export function missingKeys(reference: Catalogue, candidate: Catalogue): string[] {
  const present = new Set(keysOf(candidate))
  return keysOf(reference).filter((key) => !present.has(key))
}

export function hasMessage(catalogue: Catalogue, path: string): boolean {
  let current: string | Catalogue | undefined = catalogue
  for (const part of path.split('.')) {
    if (typeof current !== 'object' || !Object.hasOwn(current, part)) return false
    current = current[part]
  }
  return typeof current === 'string'
}
