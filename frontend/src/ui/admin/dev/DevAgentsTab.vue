<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { DevSummary } from '../../../core/api/types'
import { formatAuditTime } from '../../../core/domain/audit'
import { formatDuration, outcomeLook } from '../../../core/domain/dev'
import DataTable, { type DataColumn } from '../../base/DataTable.vue'
import EmptyState from '../../base/EmptyState.vue'
import StatusPill from '../../base/StatusPill.vue'

const props = defineProps<{ summary: DevSummary }>()
const { t, locale } = useI18n()

const runColumns = computed<DataColumn[]>(() => [
  { key: 'type', label: t('dev.col.type') },
  { key: 'started', label: t('dev.col.started') },
  { key: 'duration', label: t('dev.col.duration'), numeric: true },
  { key: 'calls', label: t('dev.col.calls'), numeric: true },
  { key: 'outcome', label: t('dev.col.outcome') }
])

const totalColumns = computed<DataColumn[]>(() => [
  { key: 'type', label: t('dev.col.type') },
  { key: 'runs', label: t('dev.col.runs'), numeric: true },
  { key: 'duration', label: t('dev.col.duration'), numeric: true },
  { key: 'calls', label: t('dev.col.calls'), numeric: true },
  { key: 'cutOff', label: t('dev.col.cutOff'), numeric: true },
  { key: 'lost', label: t('dev.col.lost'), numeric: true },
  { key: 'running', label: t('dev.col.running'), numeric: true }
])

const totals = computed(() => props.summary.totals.map((row) => ({ ...row, id: row.type })))
</script>

<template>
  <div class="dev-agents" data-test="dev-agents">
    <section>
      <h2 class="dev-agents__title">{{ t('dev.runs') }}</h2>
      <EmptyState v-if="summary.runs.length === 0" :text="t('dev.noRuns')" icon="o_smart_toy" />
      <DataTable v-else :columns="runColumns" :rows="summary.runs" data-test="runs-table">
        <template #cell-type="{ row }">{{ row.type }}</template>
        <template #cell-started="{ row }">{{ row.started_at ? formatAuditTime(row.started_at, locale) : '–' }}</template>
        <template #cell-duration="{ row }">{{ formatDuration(row.secs) }}</template>
        <template #cell-calls="{ row }">{{ row.calls ?? '–' }}</template>
        <template #cell-outcome="{ row }">
          <StatusPill
            :tone="outcomeLook(row.outcome).tone"
            :icon="outcomeLook(row.outcome).icon"
            :label="t(`dev.outcome.${row.outcome}`)"
            :data-test="`outcome-${row.outcome}`"
          />
        </template>
      </DataTable>
    </section>
    <section v-if="totals.length > 0">
      <h2 class="dev-agents__title">{{ t('dev.totals') }}</h2>
      <DataTable :columns="totalColumns" :rows="totals" data-test="totals-table">
        <template #cell-type="{ row }">{{ row.type }}</template>
        <template #cell-runs="{ row }">{{ row.runs }}</template>
        <template #cell-duration="{ row }">{{ formatDuration(row.secs) }}</template>
        <template #cell-calls="{ row }">{{ row.calls }}</template>
        <template #cell-cutOff="{ row }">{{ row.cut_off }}</template>
        <template #cell-lost="{ row }">{{ row.lost }}</template>
        <template #cell-running="{ row }">{{ row.running }}</template>
      </DataTable>
    </section>
  </div>
</template>

<style scoped>
.dev-agents { display: flex; flex-direction: column; gap: var(--space-4); }
.dev-agents__title { margin: 0 0 var(--space-2); font-size: var(--text-lg); }
</style>
