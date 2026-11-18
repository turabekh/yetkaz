<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useHealthStore } from '../../core/stores/health'
import StatusPill, { type StatusTone } from '../base/StatusPill.vue'

const { t } = useI18n()
const health = useHealthStore()

const view = computed((): { tone: StatusTone; icon: string } => {
  switch (health.state) {
    case 'ok':
      return { tone: 'done', icon: 'o_check_circle' }
    case 'down':
      return { tone: 'danger', icon: 'o_error' }
    case 'loading':
      return { tone: 'info', icon: 'o_sync' }
    default:
      return { tone: 'neutral', icon: 'o_help' }
  }
})

const label = computed(() => {
  const params = { label: t('health.label'), state: t(`health.${health.state}`) }
  return health.version
    ? t('health.summaryWithVersion', { ...params, version: health.version })
    : t('health.summary', params)
})

onMounted(() => {
  void health.check()
})
</script>

<template>
  <div class="health-badge">
    <StatusPill live :tone="view.tone" :icon="view.icon" :label="label" />
    <q-btn
      v-if="health.state === 'down'"
      flat
      dense
      no-caps
      color="primary"
      :label="t('health.retry')"
      class="health-badge__retry"
      @click="health.check()"
    />
  </div>
</template>

<style scoped>
.health-badge { display: inline-flex; align-items: center; gap: var(--space-2); }
.health-badge__retry { min-height: var(--touch); }
</style>
