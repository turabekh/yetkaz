import type { StocktakeLine, StocktakeSummary } from '../api/stocktakes'
import { milliToText, toMilli } from './quantity'

export type LineFilter = 'uncounted' | 'all' | 'difference'

export function parseCounted(text: string, allowZero = true): string | null {
  const trimmed = text.trim().replace(',', '.')
  if (!/^\d+(\.\d{1,3})?$/.test(trimmed)) return null
  const milli = toMilli(trimmed)
  if (milli > 999_999_999_999 || (!allowZero && milli === 0)) return null
  return milliToText(milli)
}

export function hasDifference(line: StocktakeLine): boolean {
  return line.difference !== null && toMilli(line.difference) !== 0
}

export function searchKey(text: string): string {
  return text.toLowerCase().replace(/[ʻʼ'‘’`]/g, '').trim()
}

export function filterLines(lines: readonly StocktakeLine[], filter: LineFilter, query = ''): StocktakeLine[] {
  const key = searchKey(query)
  return lines.filter((line) => {
    if (key && !searchKey(line.name_uz).includes(key) && !searchKey(line.name_ru).includes(key)) return false
    if (filter === 'uncounted') return line.counted === null
    if (filter === 'difference') return hasDifference(line)
    return true
  })
}

export function summarize(lines: readonly StocktakeLine[]): StocktakeSummary {
  let valueUp = 0
  let valueDown = 0
  let counted = 0
  let changed = 0
  let withoutCost = 0
  for (const line of lines) {
    if (line.counted === null) continue
    counted += 1
    if (hasDifference(line)) changed += 1
    if (line.last_cost === null) withoutCost += 1
    const impact = line.value_impact ?? 0
    if (impact > 0) valueUp += impact
    else valueDown += impact
  }
  return {
    total_lines: lines.length,
    counted_lines: counted,
    uncounted_lines: lines.length - counted,
    changed_lines: changed,
    value_up: valueUp,
    value_down: valueDown,
    value_net: valueUp + valueDown,
    lines_without_cost: withoutCost
  }
}

export interface CountRule {
  step: string
  weighed: boolean
}

export function countRule(line: Pick<StocktakeLine, 'step' | 'is_weighed'>): CountRule {
  return { step: line.step, weighed: line.is_weighed }
}

export type CountProblem = 'stocktake.qty_invalid' | 'stocktake.qty_step'

export function countProblem(text: string, rule: CountRule): CountProblem | null {
  const counted = parseCounted(text)
  if (counted === null) return 'stocktake.qty_invalid'
  const stepMilli = toMilli(rule.step)
  if (!rule.weighed && stepMilli > 0 && toMilli(counted) % stepMilli !== 0) return 'stocktake.qty_step'
  return null
}
