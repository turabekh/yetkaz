import type { Category } from '../api/categories'

export const maxCategoryDepth = 3

export interface CategoryRow {
  category: Category
  depth: number
  index: number
  siblingIds: string[]
}

export interface CategoryNode {
  category: Category
  children: CategoryNode[]
}

function bySort(a: Category, b: Category): number {
  return a.sort - b.sort || a.name_uz.localeCompare(b.name_uz)
}

export function childrenOf(items: readonly Category[], parentId: string | null): Category[] {
  return items.filter((item) => item.parent_id === parentId).sort(bySort)
}

export function buildTree(items: readonly Category[], parentId: string | null = null): CategoryNode[] {
  return childrenOf(items, parentId).map((category) => ({ category, children: buildTree(items, category.id) }))
}

export function flattenTree(items: readonly Category[]): CategoryRow[] {
  const rows: CategoryRow[] = []
  const walk = (parentId: string | null, depth: number) => {
    const siblings = childrenOf(items, parentId)
    const siblingIds = siblings.map((item) => item.id)
    siblings.forEach((category, index) => {
      rows.push({ category, depth, index, siblingIds })
      walk(category.id, depth + 1)
    })
  }
  walk(null, 0)
  return rows
}

export function descendantIds(items: readonly Category[], id: string): Set<string> {
  const found = new Set<string>()
  const queue = [id]
  while (queue.length > 0) {
    const current = queue.shift() as string
    for (const item of items) {
      if (item.parent_id === current && !found.has(item.id)) {
        found.add(item.id)
        queue.push(item.id)
      }
    }
  }
  return found
}

export function depthOf(items: readonly Category[], id: string): number {
  const byId = new Map(items.map((item) => [item.id, item]))
  let depth = 0
  let current = byId.get(id)
  while (current?.parent_id) {
    depth += 1
    current = byId.get(current.parent_id)
  }
  return depth
}

export function subtreeHeight(items: readonly Category[], id: string): number {
  const children = items.filter((item) => item.parent_id === id)
  return 1 + Math.max(0, ...children.map((child) => subtreeHeight(items, child.id)))
}

export function moveTargets(items: readonly Category[], id: string): Category[] {
  const excluded = descendantIds(items, id)
  excluded.add(id)
  const height = subtreeHeight(items, id)
  return flattenTree(items)
    .map((row) => row.category)
    .filter((item) => !excluded.has(item.id) && depthOf(items, item.id) + 1 + height <= maxCategoryDepth)
}

export function canBeParent(items: readonly Category[], id: string): boolean {
  return depthOf(items, id) + 1 < maxCategoryDepth
}

export function swapSibling(siblingIds: readonly string[], index: number, direction: -1 | 1): string[] | null {
  const target = index + direction
  if (target < 0 || target >= siblingIds.length) return null
  const next = [...siblingIds]
  const moved = next[index] as string
  next[index] = next[target] as string
  next[target] = moved
  return next
}

export interface CategoryOption {
  id: string
  label: string
  depth: number
}

export function categoryOptions(items: readonly Category[]): CategoryOption[] {
  return flattenTree(items).map((row) => ({
    id: row.category.id,
    label: `${'— '.repeat(row.depth)}${row.category.name_uz}`,
    depth: row.depth
  }))
}
