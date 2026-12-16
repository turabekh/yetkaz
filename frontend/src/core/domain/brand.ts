import type { Brand, BrandColors } from '../api/brand'
import { minWhiteContrast } from './brandPresets'

export type Rgb = readonly [number, number, number]
export type CssVar = readonly [string, string]

const hexPattern = /^#?([0-9a-f]{6})$/i

export function normalizeHex(value: string): string | null {
  const match = hexPattern.exec(value.trim())
  return match?.[1] ? `#${match[1].toUpperCase()}` : null
}

export function hexToRgb(value: string): Rgb | null {
  const hex = normalizeHex(value)
  if (!hex) return null
  return [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)]
}

function rgbToHex(rgb: readonly number[]): string {
  return `#${rgb.map((part) => Math.round(Math.min(255, Math.max(0, part))).toString(16).padStart(2, '0')).join('').toUpperCase()}`
}

function channel(value: number): number {
  const unit = value / 255
  return unit <= 0.03928 ? unit / 12.92 : ((unit + 0.055) / 1.055) ** 2.4
}

export function relativeLuminance(rgb: Rgb): number {
  return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2])
}

export function contrastWithWhite(hex: string): number | null {
  const rgb = hexToRgb(hex)
  if (!rgb) return null
  return 1.05 / (relativeLuminance(rgb) + 0.05)
}

export function readableWithWhite(hex: string): boolean {
  const ratio = contrastWithWhite(hex)
  return ratio !== null && ratio >= minWhiteContrast
}

export function mixHex(hex: string, target: Rgb, amount: number): string {
  const rgb = hexToRgb(hex)
  if (!rgb) return hex
  return rgbToHex(rgb.map((part, index) => part + ((target[index] ?? 0) - part) * amount))
}

export function previewColors(hex: string): Pick<BrandColors, 'primary' | 'primary_press' | 'primary_tint'> {
  return { primary: normalizeHex(hex) ?? hex, primary_press: mixHex(hex, [0, 0, 0], 0.16), primary_tint: mixHex(hex, [255, 255, 255], 0.88) }
}

export function brandCssVars(colors: BrandColors): CssVar[] {
  return [
    ['--brand-primary', colors.primary],
    ['--brand-primary-press', colors.primary_press],
    ['--brand-primary-tint', colors.primary_tint],
    ['--brand-primary-dark', colors.primary_dark],
    ['--brand-primary-dark-press', colors.primary_dark_press],
    ['--brand-primary-dark-tint', colors.primary_dark_tint]
  ]
}

export function themeCssVars(colors: BrandColors, theme: 'light' | 'dark'): CssVar[] {
  return theme === 'dark'
    ? [['--primary', colors.primary_dark], ['--primary-press', colors.primary_dark_press], ['--primary-tint', colors.primary_dark_tint]]
    : [['--primary', colors.primary], ['--primary-press', colors.primary_press], ['--primary-tint', colors.primary_tint]]
}

export function isBrand(value: unknown): value is Brand {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  const colors = record.colors as Record<string, unknown> | null | undefined
  return typeof record.name === 'string' && typeof colors === 'object' && colors !== null && typeof colors.primary === 'string'
}

export function brandInitial(name: string): string {
  return name.trim().charAt(0).toUpperCase()
}
