<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { StocktakeStatus } from '../../../core/api/stocktakes'
import StatusPill from '../../base/StatusPill.vue'

const props = defineProps<{ status: StocktakeStatus }>()
const { t } = useI18n()

const view = computed(() => {
  if (props.status === 'posted') return { tone: 'done' as const, icon: 'o_check_circle', label: t('stocktakesAdmin.statusPosted') }
  if (props.status === 'cancelled') return { tone: 'danger' as const, icon: 'o_block', label: t('stocktakesAdmin.statusCancelled') }
  return { tone: 'info' as const, icon: 'o_fact_check', label: t('stocktakesAdmin.statusCounting') }
})
</script>

<template>
  <StatusPill :tone="view.tone" :icon="view.icon" :label="view.label" data-test="stocktake-status" />
</template>
