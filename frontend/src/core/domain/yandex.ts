export const trackingUrlMax = 500
export const externalIdMax = 100
const feeMax = 2 ** 53 - 1

export type TrackingUrlProblem = 'required' | 'invalid' | 'length'

export function trackingUrlProblem(text: string): TrackingUrlProblem | null {
  const value = text.trim()
  if (!value) return 'required'
  if (value.length > trackingUrlMax) return 'length'
  try {
    const url = new URL(value)
    return url.protocol === 'https:' && url.hostname ? null : 'invalid'
  } catch {
    return 'invalid'
  }
}

export function parseYandexFee(text: string): number | null | 'invalid' {
  const value = text.replace(/\s/g, '')
  if (!value) return null
  if (!/^\d+$/.test(value)) return 'invalid'
  const amount = Number(value)
  return amount <= feeMax ? amount : 'invalid'
}

export function prepaymentRequired(quote: { deliverable: boolean; requires_prepayment?: boolean | null } | null): boolean {
  return quote?.deliverable === true && 'requires_prepayment' in quote && quote.requires_prepayment === true
}
