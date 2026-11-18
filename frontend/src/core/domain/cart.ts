import type { CartLine, CartView } from '../api/cart'
import type { ProductCardData } from '../api/catalog'
import { milliToText, toMilli } from './quantity'

export const emptyCart: CartView = { lines: [], count: 0, subtotal: 0, unavailable_count: 0 }

export function lineTotal(price: number, qty: string): number {
  return Math.floor((price * toMilli(qty) + 500) / 1000)
}

export function qtyText(qty: number | string): string {
  return milliToText(toMilli(qty))
}

export function draftLine(product: ProductCardData, qty: string): CartLine {
  return {
    product_id: product.id,
    name_uz: product.name_uz,
    name_ru: product.name_ru,
    unit: product.unit,
    step: product.step,
    is_weighed: product.is_weighed,
    price: product.price,
    qty,
    line_total: lineTotal(product.price, qty),
    availability: product.availability,
    photo: product.photo,
    flag: null
  }
}

export function withOverlay(view: CartView, overlay: Record<string, string | null>, drafts: Record<string, ProductCardData>): CartView {
  const seen = new Set<string>()
  const lines: CartLine[] = []
  for (const line of view.lines) {
    seen.add(line.product_id)
    if (!(line.product_id in overlay)) {
      lines.push(line)
      continue
    }
    const qty = overlay[line.product_id]
    if (qty) lines.push({ ...line, qty, line_total: lineTotal(line.price, qty) })
  }
  for (const [productId, qty] of Object.entries(overlay)) {
    const draft = drafts[productId]
    if (!seen.has(productId) && qty && draft) lines.push(draftLine(draft, qty))
  }
  const live = lines.filter((line) => line.flag === null)
  return {
    lines,
    count: lines.length,
    subtotal: live.reduce((sum, line) => sum + line.line_total, 0),
    unavailable_count: lines.length - live.length
  }
}

export function unitKey(unit: string): string {
  return `cart.units.${unit}`
}

export function isCartView(value: unknown): value is CartView {
  return typeof value === 'object' && value !== null && Array.isArray((value as { lines?: unknown }).lines)
}

export function cartOwner(status: 'unknown' | 'signed_in' | 'signed_out', userId: string | null, roles: readonly string[] | null): string | null {
  if (status === 'unknown') return null
  if (status === 'signed_out' || !userId) return 'guest'
  return roles?.includes('customer') ? `user:${userId}` : null
}
