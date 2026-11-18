import type { ProductDetail, ProductInput, ProductPatch, ProductUnit } from '../api/products'
import { groupThousands } from './money'

export interface ProductForm {
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
  priceText: string
  category_id: string | null
  shelf_location: string
  track_expiry: boolean
  low_stock_threshold: string
  active: boolean
  aliases: string[]
  barcodes: string[]
}

export type ProductField =
  | 'name_uz'
  | 'name_ru'
  | 'unit'
  | 'step'
  | 'is_weighed'
  | 'price'
  | 'category_id'
  | 'shelf_location'
  | 'low_stock_threshold'
  | 'aliases'
  | 'barcodes'

const weighedUnits: readonly ProductUnit[] = ['kg', 'l']

export function canBeWeighed(unit: ProductUnit): boolean {
  return weighedUnits.includes(unit)
}

export function emptyProductForm(): ProductForm {
  return {
    name_uz: '',
    name_ru: '',
    unit: 'piece',
    step: '1',
    is_weighed: false,
    priceText: '',
    category_id: null,
    shelf_location: '',
    track_expiry: false,
    low_stock_threshold: '',
    active: true,
    aliases: [],
    barcodes: []
  }
}

export function trimQuantity(value: string): string {
  if (!value.includes('.')) return value
  return value.replace(/0+$/, '').replace(/\.$/, '')
}

export function formatPriceInput(text: string): string {
  const digits = text.replace(/\D/g, '').replace(/^0+(?=\d)/, '')
  return groupThousands(digits)
}

export function parsePrice(text: string): number | null {
  const digits = text.replace(/\s/g, '')
  if (!/^\d+$/.test(digits)) return null
  const value = Number(digits)
  return Number.isSafeInteger(value) ? value : null
}

export function formFromProduct(product: ProductDetail): ProductForm {
  return {
    name_uz: product.name_uz,
    name_ru: product.name_ru,
    unit: product.unit,
    step: trimQuantity(product.step),
    is_weighed: product.is_weighed,
    priceText: formatPriceInput(String(product.price)),
    category_id: product.category_id,
    shelf_location: product.shelf_location ?? '',
    track_expiry: product.track_expiry,
    low_stock_threshold: product.low_stock_threshold === null ? '' : trimQuantity(product.low_stock_threshold),
    active: product.active,
    aliases: product.aliases.filter((alias) => alias.source === 'manual').map((alias) => alias.text),
    barcodes: [...product.barcodes]
  }
}

function blankToNull(value: string): string | null {
  const trimmed = value.trim()
  return trimmed === '' ? null : trimmed
}

export function productInput(form: ProductForm): ProductInput | null {
  const price = parsePrice(form.priceText)
  if (price === null) return null
  return {
    name_uz: form.name_uz.trim(),
    name_ru: form.name_ru.trim(),
    unit: form.unit,
    price,
    step: form.step.trim(),
    is_weighed: canBeWeighed(form.unit) && form.is_weighed,
    category_id: form.category_id,
    shelf_location: blankToNull(form.shelf_location),
    track_expiry: form.track_expiry,
    low_stock_threshold: blankToNull(form.low_stock_threshold),
    active: form.active,
    aliases: form.aliases,
    barcodes: form.barcodes
  }
}

function sameValue(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

function sameQuantity(a: string | null, b: string | null): boolean {
  if (a === null || b === null) return a === b
  return Number(a) === Number(b)
}

export function productPatch(initial: ProductForm, form: ProductForm): ProductPatch | null {
  const before = productInput(initial)
  const after = productInput(form)
  if (!after) return null
  const patch: Record<string, unknown> = {}
  for (const key of Object.keys(after) as (keyof ProductInput)[]) {
    const a = before?.[key] ?? null
    const b = after[key]
    const same = key === 'step' || key === 'low_stock_threshold' ? sameQuantity(a as string | null, b as string | null) : sameValue(a, b)
    if (!same) patch[key] = b
  }
  return patch as ProductPatch
}

export function addAlias(aliases: readonly string[], text: string): string[] {
  const trimmed = text.trim()
  if (!trimmed) return [...aliases]
  const lower = trimmed.toLocaleLowerCase()
  if (aliases.some((alias) => alias.toLocaleLowerCase() === lower)) return [...aliases]
  return [...aliases, trimmed]
}

export function removeAlias(aliases: readonly string[], text: string): string[] {
  return aliases.filter((alias) => alias !== text)
}

const fieldByCode: Record<string, ProductField> = {
  'product.name_taken': 'name_uz',
  'product.name_invalid': 'name_uz',
  'product.unit_invalid': 'unit',
  'product.step_invalid': 'step',
  'product.weighed_unit': 'is_weighed',
  'product.price_invalid': 'price',
  'product.threshold_invalid': 'low_stock_threshold',
  'product.shelf_invalid': 'shelf_location',
  'product.category_not_found': 'category_id',
  'product.alias_invalid': 'aliases',
  'product.barcode_invalid': 'barcodes',
  'product.barcode_taken': 'barcodes'
}

export function productErrorField(code: string): ProductField | null {
  return fieldByCode[code] ?? null
}

export function pageCount(total: number, limit: number): number {
  return Math.max(1, Math.ceil(total / limit))
}

export function cleanBarcode(text: string): string | null {
  const code = text.trim()
  if (code.length < 1 || code.length > 64) return null
  return /^[\x21-\x7e]+$/.test(code) ? code : null
}

export function addBarcode(barcodes: readonly string[], text: string): string[] {
  const code = cleanBarcode(text)
  if (code === null || barcodes.includes(code)) return [...barcodes]
  return [...barcodes, code]
}

export function removeBarcode(barcodes: readonly string[], code: string): string[] {
  return barcodes.filter((item) => item !== code)
}

export function prefilledProductForm(barcode: unknown): ProductForm {
  const form = emptyProductForm()
  return typeof barcode === 'string' ? { ...form, barcodes: addBarcode([], barcode) } : form
}
