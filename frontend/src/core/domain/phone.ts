export const phonePrefix = '+998'
export const nationalLength = 9
export const phoneExample = '90 123 45 67'

const countryCode = '998'
const nationalPattern = /^[1-9]\d{8}$/

export function nationalDigits(raw: string): string {
  const digits = raw.replace(/\D/g, '').replace(/^0+/, '')
  const withCountry = raw.trim().startsWith('+') || digits.length >= countryCode.length + nationalLength
  const local = withCountry && digits.startsWith(countryCode) ? digits.slice(countryCode.length) : digits
  return local.replace(/^0+/, '').slice(0, nationalLength)
}

export function formatNational(raw: string): string {
  const digits = nationalDigits(raw)
  const groups = [digits.slice(0, 2), digits.slice(2, 5), digits.slice(5, 7), digits.slice(7, 9)]
  return groups.filter((group) => group !== '').join(' ')
}

export function isCompleteNational(raw: string): boolean {
  return nationalPattern.test(nationalDigits(raw))
}

export function remainingDigits(raw: string): number {
  return nationalLength - nationalDigits(raw).length
}

export function caretAfterDigits(formatted: string, digitCount: number): number {
  if (digitCount <= 0) return 0
  let seen = 0
  for (let index = 0; index < formatted.length; index += 1) {
    if (/\d/.test(formatted.charAt(index))) seen += 1
    if (seen === digitCount) return index + 1
  }
  return formatted.length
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

export function phoneToSend(raw: string): string {
  return isCompleteNational(raw) ? canonicalPhone(raw) : raw.trim()
}
