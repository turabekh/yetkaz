<script setup lang="ts">
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { formatOrderDate } from '../../../core/domain/orders'
import { durationMinutes, isDashboardMetric, isDashboardRange } from '../../../core/domain/dashboard'
import { useDashboardItemsStore } from '../../../core/stores/dashboard'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'

const { t, locale } = useI18n()
const route = useRoute()
const store = useDashboardItemsStore()
const itemLimit = 500

const metric = computed(() => {
  const value = route.params.metric
  return isDashboardMetric(value) ? value : null
})
const range = computed(() => (isDashboardRange(route.query.range) ? route.query.range : 'today'))
const durationReport = computed(() => (store.report && store.report.metric !== 'instore_sales' ? store.report : null))
const salesReport = computed(() => (store.report && store.report.metric === 'instore_sales' ? store.report : null))

function minutesText(seconds: number | null): string {
  const minutes = durationMinutes(seconds)
  return minutes === null ? t('dashboard.none') : t('dashboard.minutes', { n: minutes })
}

function load() {
  if (metric.value) void store.load(metric.value, range.value)
}

watch([metric, range], load, { immediate: true })
</script>

<template>
  <q-page class="items-page">
    <RouterLink :to="{ name: 'admin-home' }" class="items-page__back" data-test="items-back">
      <q-icon name="o_arrow_back" size="20px" />
      <span>{{ t('dashboard.back') }}</span>
    </RouterLink>
    <AdminPageHeader :title="metric ? t(`dashboard.metrics.${metric}`) : t('dashboard.title')" />

    <EmptyState v-if="!metric" :text="t('dashboard.unknownMetric')" data-test="items-unknown" />
    <p v-else-if="store.state === 'loading' || store.state === 'idle'" class="items-page__muted" data-test="items-loading">
      <q-spinner size="20px" />
      <span>{{ t('dashboard.itemsLoading') }}</span>
    </p>
    <div v-else-if="store.state === 'error'" class="items-page__error" role="alert" data-test="items-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('dashboard.itemsError') }}</span>
      <AppButton variant="secondary" :label="t('dashboard.retry')" @click="load()" />
    </div>
    <template v-else-if="store.report">
      <p class="items-page__muted" data-test="items-period">{{ t('dashboard.period', { from: store.report.from, to: store.report.to }) }}</p>

      <div v-if="durationReport" class="items-page__summary" data-test="items-summary">
        <div class="items-page__figure">
          <span class="items-page__label">{{ t('dashboard.average') }}</span>
          <span class="items-page__big" data-test="items-average">{{ minutesText(durationReport.avg_seconds) }}</span>
        </div>
        <div class="items-page__figure">
          <span class="items-page__label">{{ t('dashboard.count') }}</span>
          <span class="items-page__big" data-test="items-count">{{ durationReport.count }}</span>
        </div>
      </div>
      <div v-if="salesReport" class="items-page__summary" data-test="items-summary">
        <div class="items-page__figure">
          <span class="items-page__label">{{ t('dashboard.total') }}</span>
          <MoneyText :amount="salesReport.revenue_instore" size="3xl" data-test="items-revenue" />
        </div>
        <div class="items-page__figure">
          <span class="items-page__label">{{ t('dashboard.salesSummary', { count: salesReport.sales_count }) }}</span>
          <MoneyText :amount="salesReport.sales_total" size="lg" data-test="items-sales-total" />
        </div>
        <div class="items-page__figure">
          <span class="items-page__label">{{ t('dashboard.returnsSummary', { count: salesReport.returns_count }) }}</span>
          <MoneyText :amount="salesReport.returns_total" size="lg" data-test="items-returns-total" />
        </div>
      </div>

      <EmptyState v-if="store.report.items.length === 0" :text="t('dashboard.empty')" data-test="items-empty" />
      <ul v-else-if="durationReport" class="items-page__list" data-test="items-list">
        <li v-for="item in durationReport.items" :key="item.order_id">
          <RouterLink :to="{ name: 'admin-order', params: { id: item.order_id } }" class="items-page__row" data-test="items-row">
            <span class="items-page__doc">{{ t('dashboard.order', { number: item.number }) }}</span>
            <span class="items-page__time">{{ formatOrderDate(item.end, locale) }}</span>
            <span v-if="item.provider" class="items-page__time">{{ t(`dashboard.providers.${item.provider}`) }}</span>
            <span class="items-page__value" data-test="items-row-duration">{{ minutesText(item.seconds) }}</span>
          </RouterLink>
        </li>
      </ul>
      <ul v-else-if="salesReport" class="items-page__list" data-test="items-list">
        <li v-for="item in salesReport.items" :key="`${item.kind}-${item.id}`">
          <RouterLink :to="{ name: 'staff-pos-receipt', params: { kind: item.kind, id: item.id } }" class="items-page__row" data-test="items-row">
            <span class="items-page__doc">{{ t('dashboard.receipt', { kind: t(`dashboard.kinds.${item.kind}`), number: item.number }) }}</span>
            <span class="items-page__time">{{ formatOrderDate(item.at, locale) }}</span>
            <span v-if="item.cashier" class="items-page__time">{{ item.cashier }}</span>
            <MoneyText :amount="item.amount" size="md" class="items-page__value" />
          </RouterLink>
        </li>
      </ul>
      <p v-if="store.report.items.length >= itemLimit" class="items-page__muted" data-test="items-limited">{{ t('dashboard.limited', { n: itemLimit }) }}</p>
    </template>
  </q-page>
</template>

<style scoped>
.items-page { padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-4); }
.items-page__back { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); color: var(--ink-2); text-decoration: none; align-self: flex-start; }
.items-page__summary { display: flex; flex-wrap: wrap; gap: var(--space-3); }
.items-page__figure { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); min-width: 180px; }
.items-page__label { color: var(--ink-2); font-size: var(--text-sm); }
.items-page__big { font-size: var(--text-3xl); font-weight: 800; line-height: 38px; font-variant-numeric: tabular-nums; }
.items-page__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.items-page__row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3); min-height: var(--touch); padding: var(--space-2) var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); text-decoration: none; }
.items-page__doc { font-weight: 700; }
.items-page__time { color: var(--ink-2); font-size: var(--text-sm); }
.items-page__value { margin-left: auto; font-weight: 700; font-variant-numeric: tabular-nums; }
.items-page__muted, .items-page__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.items-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.items-page__error { color: var(--danger); }
@media (max-width: 599px) {
  .items-page { padding: var(--space-4); }
}
</style>
