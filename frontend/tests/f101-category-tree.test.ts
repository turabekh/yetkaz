import { describe, expect, it } from 'vitest'
import type { Category } from '../src/core/api/categories'
import { buildTree, descendantIds, flattenTree, moveTargets, swapSibling } from '../src/core/domain/categoryTree'

function cat(id: string, parent_id: string | null, sort: number): Category {
  return { id, parent_id, name_uz: id, name_ru: id, sort, product_count: 0 }
}

const items = [cat('drinks', null, 1), cat('food', null, 0), cat('milk', 'food', 1), cat('bread', 'food', 0), cat('kefir', 'milk', 0), cat('tea', 'drinks', 0)]

describe('category tree', () => {
  it('builds a tree with siblings ordered by sort', () => {
    const tree = buildTree(items)
    expect(tree.map((n) => n.category.id)).toEqual(['food', 'drinks'])
    expect(tree[0]?.children.map((n) => n.category.id)).toEqual(['bread', 'milk'])
  })

  it('flattens depth-first with depth and sibling ids', () => {
    const rows = flattenTree(items)
    expect(rows.map((r) => [r.category.id, r.depth])).toEqual([
      ['food', 0], ['bread', 1], ['milk', 1], ['kefir', 2], ['drinks', 0], ['tea', 1]
    ])
    expect(rows[2]?.siblingIds).toEqual(['bread', 'milk'])
    expect(rows[2]?.index).toBe(1)
  })

  it('finds all descendants', () => {
    expect([...descendantIds(items, 'food')].sort()).toEqual(['bread', 'kefir', 'milk'])
  })

  it('excludes self, descendants and too-deep parents from move targets', () => {
    expect(moveTargets(items, 'food').map((c) => c.id)).toEqual([])
    expect(moveTargets(items, 'milk').map((c) => c.id)).toEqual(['food', 'drinks'])
    expect(moveTargets(items, 'tea').map((c) => c.id)).toEqual(['food', 'bread', 'milk', 'drinks'])
  })

  it('swaps a sibling up or down and refuses at the edges', () => {
    expect(swapSibling(['a', 'b', 'c'], 1, -1)).toEqual(['b', 'a', 'c'])
    expect(swapSibling(['a', 'b', 'c'], 1, 1)).toEqual(['a', 'c', 'b'])
    expect(swapSibling(['a', 'b'], 0, -1)).toBeNull()
    expect(swapSibling(['a', 'b'], 1, 1)).toBeNull()
  })
})
