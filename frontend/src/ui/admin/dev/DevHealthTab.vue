<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { DevHealth } from '../../../core/api/types'
import AppCard from '../../base/AppCard.vue'
import DataTable, { type DataColumn } from '../../base/DataTable.vue'
import StatusPill from '../../base/StatusPill.vue'

const props = defineProps<{ health: DevHealth }>()
const { t } = useI18n()

const adapterColumns = computed<DataColumn[]>(() => [
  { key: 'port', label: t('dev.col.port') },
  { key: 'adapter', label: t('dev.col.adapter') }
])
const adapters = computed(() => props.health.adapters.map((row) => ({ ...row, id: row.port })))
const latency = computed(() => Math.round(props.health.database.latency_ms ?? 0))
</script>

<template>
  <div class="dev-health" data-test="dev-health">
    <p class="dev-health__env">{{ t('dev.env', { env: health.app_env }) }}</p>
    <div class="dev-health__tiles">
      <AppCard data-test="tile-database">
        <h2 class="dev-health__title">{{ t('dev.database') }}</h2>
        <StatusPill
          v-if="health.database.ok"
          tone="done"
          icon="o_check_circle"
          :label="t('dev.dbOk', { ms: latency })"
        />
        <StatusPill v-else tone="danger" icon="o_error" :label="t('dev.dbDown')" />
      </AppCard>
      <AppCard data-test="tile-worker">
        <h2 class="dev-health__title">{{ t('dev.worker') }}</h2>
        <StatusPill
          v-if="health.worker_status === 'ok'"
          tone="done"
          icon="o_check_circle"
          :label="t('dev.workerOk')"
        />
        <StatusPill v-else tone="neutral" icon="o_remove_circle_outline" :label="t('dev.workerAbsent')" />
      </AppCard>
      <AppCard data-test="tile-queue">
        <h2 class="dev-health__title">{{ t('dev.queue') }}</h2>
        <p class="dev-health__value">{{ health.queue_depth ?? '–' }}</p>
      </AppCard>
    </div>
    <section>
      <h2 class="dev-health__title">{{ t('dev.adapters') }}</h2>
      <DataTable :columns="adapterColumns" :rows="adapters" data-test="adapters-table">
        <template #cell-port="{ row }"><code>{{ row.port }}</code></template>
        <template #cell-adapter="{ row }">{{ row.adapter }}</template>
      </DataTable>
    </section>
    <section>
      <h2 class="dev-health__title">{{ t('dev.secrets') }}</h2>
      <ul class="dev-health__secrets">
        <li v-for="secret in health.secrets" :key="secret.key" data-test="secret-row">
          <span>{{ secret.label }} <code>{{ secret.env_var }}</code></span>
          <StatusPill
            :tone="secret.state === 'malformed' ? 'danger' : secret.is_set ? 'done' : 'attention'"
            :icon="secret.state === 'malformed' ? 'o_error' : secret.is_set ? 'o_lock' : 'o_lock_open'"
            :label="secret.state === 'malformed' ? t('dev.secretMalformed') : secret.is_set ? t('dev.secretSet') : t('dev.secretUnset')"
          />
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.dev-health { display: flex; flex-direction: column; gap: var(--space-4); }
.dev-health__env { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.dev-health__tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(200px, 100%), 1fr)); gap: var(--space-3); }
.dev-health__title { margin: 0 0 var(--space-2); font-size: var(--text-lg); }
.dev-health__value { margin: 0; font-size: var(--text-2xl); font-variant-numeric: tabular-nums; }
.dev-health__secrets { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.dev-health__secrets li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  min-height: var(--touch);
  padding: 0 var(--space-3);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  font-size: var(--text-sm);
}
</style>
