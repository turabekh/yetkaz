<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import AdminPageHeader from './AdminPageHeader.vue'
import type { AuditEntry, AuditFilters } from '../../core/api/types'
import { auditSummary, formatAuditTime } from '../../core/domain/audit'
import { translateErrorCode } from '../../core/i18n/errors'
import { useAuditStore } from '../../core/stores/audit'
import AppButton from '../base/AppButton.vue'
import DataTable, { type DataColumn } from '../base/DataTable.vue'
import EmptyState from '../base/EmptyState.vue'
import AuditDiffSheet from './AuditDiffSheet.vue'

const { t, locale } = useI18n()
const audit = useAuditStore()

const columns = computed<DataColumn[]>(() => [
  { key: 'time', label: t('audit.time') },
  { key: 'actor', label: t('audit.actor') },
  { key: 'impersonator', label: t('audit.impersonator') },
  { key: 'action', label: t('audit.action') },
  { key: 'entity', label: t('audit.entity') },
  { key: 'summary', label: t('audit.summaryColumn') }
])

const errorText = computed(() => (audit.errorCode ? translateErrorCode(t, audit.errorCode) : ''))
const moreErrorText = computed(() => (audit.moreErrorCode ? translateErrorCode(t, audit.moreErrorCode) : ''))

function summaryOf(entry: AuditEntry): string {
  const summary = auditSummary(entry)
  return summary ? t(summary.key, summary.params) : t('audit.none')
}

function timeOf(entry: AuditEntry): string {
  return formatAuditTime(entry.created_at, locale.value)
}

function onFilter(key: keyof AuditFilters, event: Event) {
  audit.setFilter(key, (event.target as HTMLInputElement | HTMLSelectElement).value)
}

function apply() {
  void audit.search()
}

function reset() {
  audit.resetFilters()
  void audit.search()
}

onMounted(() => {
  void audit.loadFacets()
  void audit.search()
})
</script>

<template>
  <q-page class="audit-page">
    <AdminPageHeader :title="t('audit.title')" />

    <form class="audit-filters" :aria-label="t('audit.filters')" data-test="audit-filters" @submit.prevent="apply">
      <label class="audit-filters__field">
        <span>{{ t('audit.actor') }}</span>
        <select :value="audit.filters.actorId ?? ''" data-test="filter-actor" @change="onFilter('actorId', $event)">
          <option value="">{{ t('audit.any') }}</option>
          <option v-for="actor in audit.facets.actors" :key="actor.id" :value="actor.id">{{ actor.username }}</option>
        </select>
      </label>
      <label class="audit-filters__field">
        <span>{{ t('audit.action') }}</span>
        <select :value="audit.filters.action ?? ''" data-test="filter-action" @change="onFilter('action', $event)">
          <option value="">{{ t('audit.any') }}</option>
          <option v-for="action in audit.facets.actions" :key="action" :value="action">{{ action }}</option>
        </select>
      </label>
      <label class="audit-filters__field">
        <span>{{ t('audit.entity') }}</span>
        <select :value="audit.filters.entity ?? ''" data-test="filter-entity" @change="onFilter('entity', $event)">
          <option value="">{{ t('audit.any') }}</option>
          <option v-for="entity in audit.facets.entities" :key="entity" :value="entity">{{ entity }}</option>
        </select>
      </label>
      <label class="audit-filters__field">
        <span>{{ t('audit.dateFrom') }}</span>
        <input type="date" :value="audit.filters.dateFrom ?? ''" data-test="filter-date-from" @change="onFilter('dateFrom', $event)">
      </label>
      <label class="audit-filters__field">
        <span>{{ t('audit.dateTo') }}</span>
        <input type="date" :value="audit.filters.dateTo ?? ''" data-test="filter-date-to" @change="onFilter('dateTo', $event)">
      </label>
      <div class="audit-filters__actions">
        <AppButton type="submit" :label="t('audit.apply')" :loading="audit.state === 'loading'" data-test="filter-apply" />
        <AppButton variant="quiet" :label="t('audit.reset')" data-test="filter-reset" @click="reset" />
      </div>
    </form>
    <p v-if="audit.facetsErrorCode" class="audit-page__note" data-test="facets-error">{{ t('audit.facetsError') }}</p>

    <div v-if="audit.state === 'loading' || audit.state === 'idle'" class="audit-page__status" data-test="audit-loading">
      <q-spinner size="24px" />
      <span>{{ t('base.loading') }}</span>
    </div>
    <div v-else-if="audit.state === 'error'" class="audit-page__error" role="alert" data-test="audit-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ errorText }}</span>
      <AppButton variant="secondary" :label="t('audit.retry')" @click="apply" />
    </div>
    <EmptyState v-else-if="audit.items.length === 0" :text="t('audit.empty')" icon="o_history" data-test="audit-empty" />
    <template v-else>
      <DataTable stacked :columns="columns" :rows="audit.items" :selected-id="audit.selectedId" @row-click="audit.open($event.id)">
        <template #cell-time="{ row }">{{ timeOf(row) }}</template>
        <template #cell-actor="{ row }">{{ row.actor_username ?? t('audit.system') }}</template>
        <template #cell-impersonator="{ row }">{{ row.impersonator_username ?? t('audit.none') }}</template>
        <template #cell-action="{ row }"><code>{{ row.action }}</code></template>
        <template #cell-entity="{ row }">{{ row.entity }}</template>
        <template #cell-summary="{ row }">{{ summaryOf(row) }}</template>
      </DataTable>
      <p v-if="moreErrorText" class="audit-page__error" role="alert" data-test="audit-more-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ moreErrorText }}</span>
      </p>
      <div v-if="audit.hasMore" class="audit-page__more">
        <AppButton
          variant="secondary"
          :label="t('audit.loadMore')"
          :loading="audit.loadingMore"
          data-test="audit-load-more"
          @click="audit.loadMore()"
        />
      </div>
    </template>

    <AuditDiffSheet v-if="audit.selected" :entry="audit.selected" @close="audit.close()" />
  </q-page>
</template>

<style scoped>
.audit-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.audit-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--space-3);
  padding: var(--space-3);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
}
.audit-filters__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-xs); color: var(--ink-2); min-width: 150px; flex: 1 1 150px; }
.audit-filters__field select,
.audit-filters__field input {
  min-height: var(--touch);
  padding: 0 var(--space-2);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-size: var(--text-sm);
}
.audit-filters__actions { display: flex; gap: var(--space-2); }
.audit-page__status, .audit-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.audit-page__status { color: var(--ink-2); }
.audit-page__error { color: var(--danger); flex-wrap: wrap; }
.audit-page__note { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.audit-page__more { display: flex; justify-content: center; }
@media (max-width: 599px) {
  .audit-filters__field { flex: 1 1 130px; min-width: 0; }
  .audit-filters__field select, .audit-filters__field input { min-width: 0; width: 100%; box-sizing: border-box; }
}
</style>
