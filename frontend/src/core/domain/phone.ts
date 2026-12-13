export const phonePrefix = '+998'
export const nationalLength = 9

const countryCode = '998'
const nationalPattern = /^[1-9]\d{8}$/

export function nationalDigits(raw: string): string {
  const digits = raw.replace(/\D/g, '')
  return digits.length > nationalLength && digits.startsWith(countryCode) ? digits.slice(countryCode.length) : digits
}

export function formatNational(raw: string): string {
  const digits = nationalDigits(raw)
  const groups = [digits.slice(0, 2), digits.slice(2, 5), digits.slice(5, 7), digits.slice(7, 9), digits.slice(9)]
  return groups.filter((group) => group !== '').join(' ')
}

export function isCompleteNational(raw: string): boolean {
  return nationalPattern.test(nationalDigits(raw))
}

export function hasPhoneProblem(raw: string): boolean {
  const digits = nationalDigits(raw)
  return digits.length > nationalLength || digits.startsWith('0')
}

export function canonicalPhone(raw: string): string {
  return `${phonePrefix}${nationalDigits(raw)}`
}

export function formatPhone(canonical: string | null | undefined): string {
  if (!canonical) return ''
  return `${phonePrefix} ${formatNational(canonical)}`
}

export function looksLikePhone(raw: string): boolean {
  const text = raw.trim()
  return /^[+\d\s()-]+$/.test(text) && nationalDigits(text).length >= 7
}
