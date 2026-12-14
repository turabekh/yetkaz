export type Unit = 'piece' | 'kg' | 'litre'

export const QTY_SCALE = 1000

export function toMilli(qty: number | string): number {
  const text = typeof qty === 'number' ? qty.toFixed(3) : qty.trim()
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(text)
  if (!match) throw new Error(`invalid quantity: ${String(qty)}`)
  const [, sign, whole = '0', fraction = ''] = match
  const roundUp = Number(fraction.charAt(3) || '0') >= 5 ? 1 : 0
  const milli = Number(whole) * QTY_SCALE + Number(fraction.slice(0, 3).padEnd(3, '0')) + roundUp
  return sign === '-' && milli !== 0 ? -milli : milli
}

export function fromMilli(milli: number): number {
  return milli / QTY_SCALE
}

export function milliToText(milli: number): string {
  const negative = milli < 0
  const abs = Math.abs(milli)
  const whole = Math.floor(abs / QTY_SCALE)
  const fraction = (abs % QTY_SCALE).toString().padStart(3, '0').replace(/0+$/, '')
  const text = fraction ? `${whole}.${fraction}` : `${whole}`
  return negative ? `-${text}` : text
}

export interface StepRange {
  step: number
  min: number
  max?: number | undefined
}

export function stepUp(qty: number | string, range: StepRange): number {
  const step = toMilli(range.step)
  const min = toMilli(range.min)
  const next = Math.max(toMilli(qty) + step, min)
  const capped = range.max === undefined ? next : Math.min(next, toMilli(range.max))
  return fromMilli(capped)
}

export function stepDown(qty: number | string, range: StepRange): number {
  const step = toMilli(range.step)
  const min = toMilli(range.min)
  const next = toMilli(qty) - step
  return fromMilli(Math.max(next, min))
}

export function isAtMin(qty: number | string, range: StepRange): boolean {
  return toMilli(qty) <= toMilli(range.min)
}

export function isAtMax(qty: number | string, range: StepRange): boolean {
  return range.max !== undefined && toMilli(qty) >= toMilli(range.max)
}

export function typedQty(text: string, range: StepRange): number | null {
  const clean = text.trim().replace(',', '.')
  if (!/^(\d+\.?\d*|\.\d+)$/.test(clean)) return null
  const step = toMilli(range.step)
  const typed = toMilli(clean.startsWith('.') ? `0${clean}` : clean.replace(/\.$/, ''))
  if (step <= 0) return null
  if (typed === 0) return 0
  const snapped = Math.max(Math.round(typed / step) * step, toMilli(range.min))
  return fromMilli(range.max === undefined ? snapped : Math.min(snapped, toMilli(range.max)))
}

export function formatQty(qty: number | string, unitLabel: string): string {
  return `${milliToText(toMilli(qty)).replace('.', ',')} ${unitLabel}`
}
