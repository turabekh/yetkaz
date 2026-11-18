import type { Availability, LocalNames } from '../api/catalog'
import type { ProductUnit } from '../api/products'

export type AvailabilityTone = 'done' | 'attention' | 'danger'

export interface AvailabilityView {
  tone: AvailabilityTone
  icon: string
  labelKey: string
}

const availabilityViews: Record<Availability, AvailabilityView> = {
  in: { tone: 'done', icon: 'o_check_circle', labelKey: 'catalog.availability.in' },
  low: { tone: 'attention', icon: 'o_warning', labelKey: 'catalog.availability.low' },
  out: { tone: 'danger', icon: 'o_block', labelKey: 'catalog.availability.out' }
}

export function availabilityView(availability: Availability): AvailabilityView {
  return availabilityViews[availability]
}

export function localName(names: LocalNames, locale: string): string {
  return locale === 'ru' ? names.name_ru || names.name_uz : names.name_uz || names.name_ru
}

export function pricedPerUnit(unit: ProductUnit): boolean {
  return unit === 'kg' || unit === 'l'
}

export function searchQuery(text: string): string | null {
  const trimmed = text.trim()
  return trimmed ? trimmed : null
}
