import { computed, type ComputedRef } from 'vue'
import { useI18n } from 'vue-i18n'
import { useBrandStore } from '../../core/stores/brand'

export function useBrandName(): ComputedRef<string> {
  const { t } = useI18n()
  const brand = useBrandStore()
  return computed(() => brand.name || t('app.name'))
}
