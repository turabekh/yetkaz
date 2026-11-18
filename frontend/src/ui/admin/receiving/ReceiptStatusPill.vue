<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ReceiptStatus } from '../../../core/api/receiving'
import StatusPill from '../../base/StatusPill.vue'

const props = defineProps<{ status: ReceiptStatus }>()
const { t } = useI18n()

const view = computed(() => {
  if (props.status === 'posted') return { tone: 'done' as const, icon: 'o_check_circle', label: t('receiptsAdmin.statusPosted') }
  if (props.status === 'reversed') return { tone: 'danger' as const, icon: 'o_undo', label: t('receiptsAdmin.statusReversed') }
  return { tone: 'info' as const, icon: 'o_edit_note', label: t('receiptsAdmin.statusDraft') }
})
</script>

<template>
  <StatusPill :tone="view.tone" :icon="view.icon" :label="view.label" data-test="receipt-status" />
</template>
