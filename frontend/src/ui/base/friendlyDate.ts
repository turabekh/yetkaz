import { useI18n } from 'vue-i18n'
import { friendlyDate } from '../../core/domain/friendlyDate'

export function useFriendlyDate(): (iso: string) => string {
  const { t } = useI18n()
  return (iso: string) => {
    const value = friendlyDate(iso, new Date())
    if (!value) return iso
    if (value.kind === 'today' || value.kind === 'yesterday') return t(`dates.${value.kind}`, { time: value.time })
    const month = t(`dates.month.m${value.month}`)
    if (value.kind === 'date') return t('dates.date', { day: value.day, month, time: value.time })
    return t('dates.dateYear', { day: value.day, month, year: value.year, time: value.time })
  }
}
