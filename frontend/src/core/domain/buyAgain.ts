function thousandths(value: string): number | null {
  const number = Number(value)
  if (!Number.isFinite(number)) return null
  return Math.round(number * 1000)
}

export function oneTapQty(lastQty: string | null | undefined, step: string): string {
  const stepUnits = thousandths(step)
  const lastUnits = lastQty == null ? null : thousandths(lastQty)
  if (stepUnits === null || stepUnits <= 0 || lastUnits === null || lastUnits < stepUnits || lastUnits % stepUnits !== 0) return step
  return lastQty as string
}
