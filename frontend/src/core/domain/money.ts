export function groupThousands(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ' ')
}

export function formatMoneyAmount(som: number | bigint): string {
  if (typeof som === 'number' && !Number.isSafeInteger(som)) throw new Error(`money must be a whole amount: ${som}`)
  const value = typeof som === 'bigint' ? som : BigInt(som)
  const negative = value < 0n
  const digits = groupThousands((negative ? -value : value).toString())
  return negative ? `-${digits}` : digits
}

export function formatMoney(som: number | bigint, unit: string): string {
  return `${formatMoneyAmount(som)} ${unit}`
}
