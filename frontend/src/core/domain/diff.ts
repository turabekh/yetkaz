export type DiffKind = 'added' | 'removed' | 'changed' | 'unchanged'

export interface DiffRow {
  path: string
  kind: DiffKind
  before: unknown
  after: unknown
}

type Plain = Record<string, unknown>

function isPlain(value: unknown): value is Plain {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function flatten(value: Plain | null | undefined, prefix = ''): Map<string, unknown> {
  const out = new Map<string, unknown>()
  if (!value) return out
  for (const [key, child] of Object.entries(value)) {
    const path = `${prefix}${key}`
    if (isPlain(child) && Object.keys(child).length > 0) {
      for (const [nested, leaf] of flatten(child, `${path}.`)) out.set(nested, leaf)
    } else {
      out.set(path, child)
    }
  }
  return out
}

function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

export function diffSnapshots(before: Plain | null | undefined, after: Plain | null | undefined): DiffRow[] {
  const left = flatten(before)
  const right = flatten(after)
  const paths = [...new Set([...left.keys(), ...right.keys()])].sort()
  return paths.map((path) => {
    const old = left.get(path)
    const next = right.get(path)
    const kind: DiffKind = !left.has(path)
      ? 'added'
      : !right.has(path)
        ? 'removed'
        : sameValue(old, next)
          ? 'unchanged'
          : 'changed'
    return { path, kind, before: old, after: next }
  })
}

export function formatDiffValue(value: unknown): string {
  if (value === undefined) return ''
  if (typeof value === 'string') return value
  return JSON.stringify(value)
}
