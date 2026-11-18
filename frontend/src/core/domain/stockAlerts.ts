import type { ExpiringAlert } from '../api/stockAlerts'

export const alertRowLimit = 10
export const alertPollIntervalMs = 3000
export const alertPollAttempts = 5

export interface ExpiryMessage {
  key: 'stockAlerts.expiredAgo' | 'stockAlerts.expiresToday' | 'stockAlerts.daysLeft'
  count: number
}

export function expiryMessage(item: ExpiringAlert): ExpiryMessage {
  if (item.days_left < 0) return { key: 'stockAlerts.expiredAgo', count: -item.days_left }
  if (item.days_left === 0) return { key: 'stockAlerts.expiresToday', count: 0 }
  return { key: 'stockAlerts.daysLeft', count: item.days_left }
}

const dateLocales: Record<string, string> = { uz: 'uz-Latn-UZ', ru: 'ru-RU', en: 'en-GB' }

export function formatExpiryDate(isoDate: string, locale: string): string {
  const [year, month, day] = isoDate.split('-').map(Number)
  if (!year || !month || !day) return isoDate
  return new Intl.DateTimeFormat(dateLocales[locale] ?? 'en-GB', { year: 'numeric', month: '2-digit', day: '2-digit', timeZone: 'UTC' }).format(
    new Date(Date.UTC(year, month - 1, day))
  )
}
