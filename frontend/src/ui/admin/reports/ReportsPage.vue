<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { reportKinds, reportUsesRange, type ReportKind } from '../../../core/api/reports'
import type { ProductUnit } from '../../../core/api/products'
import { formatMoney } from '../../../core/domain/money'
import { isRangeValid, rangePresets, storeToday, type RangePreset } from '../../../core/domain/reportRange'
import { qtyText, showsUnit } from '../../../core/domain/stockOverview'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useReportsStore } from '../../../core/stores/reports'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import { saveFile } from './saveFile'

const { t, locale } = useI18n()
const store = useReportsStore()
const from = ref(store.range.from)
const to = ref(store.range.to)

const usesRange = computed(() => reportUsesRange(store.kind))
const draftValid = computed(() => isRangeValid({ from: from.value, to: to.value }))
const activePreset = computed(() => store.preset)
const data = computed(() => store.data)
const isEmpty = computed(() => {
  const current = data.value
  if (!current) return true
  if (current.kind === 'sales-by-day') return current.report.items.every((row) => row.sales_count === 0)
  return current.report.items.length === 0
})

watch(() => store.range, (range) => {
  from.value = range.from
  to.value = range.to
})

function money(value: number | null): string {
  return value === null ? t('reports.none') : formatMoney(value, t('money.unit'))
}

function qty(value: string, unit: ProductUnit): string {
  if (!showsUnit(value, unit)) return qtyText(value)
  return t('reports.qty', { qty: qtyText(value), unit: t(`stockOverview.units.${unit}`) })
}

function plainQty(value: string): string {
  return qtyText(value)
}

function productName(row: { name_uz: string; name_ru: string }): string {
  return locale.value === 'ru' ? row.name_ru || row.name_uz : row.name_uz
}

function categoryName(row: { category_id: string | null; category_name_uz: string | null; category_name_ru: string | null }): string {
  if (row.category_id === null) return t('reports.uncategorised')
  const name = locale.value === 'ru' ? row.category_name_ru || row.category_name_uz : row.category_name_uz
  return name ?? t('reports.none')
}

function lastSold(row: { last_sold_at: string | null; days_since_last_sale: number | null }): string {
  if (row.last_sold_at === null || row.days_since_last_sale === null) return t('reports.neverSold')
  return t('reports.lastSold', { date: storeToday(new Date(row.last_sold_at)), days: row.days_since_last_sale })
}

function pick(kind: ReportKind) {
  void store.setKind(kind)
}

function preset(value: RangePreset) {
  void store.applyPreset(value)
}

function applyRange() {
  if (!draftValid.value) return
  void store.setRange({ from: from.value, to: to.value })
}

function exportCsv() {
  void store.exportCsv(locale.value, saveFile)
}

onMounted(() => {
  void store.load()
})
</script>

<template>
  <q-page class="reports-page">
    <AdminPageHeader :title="t('reports.title')">
      <template #action>
        <AppButton
          icon="o_download"
          variant="secondary"
          :label="store.exportState === 'pending' ? t('reports.exporting') : t('reports.export')"
          :loading="store.exportState === 'pending'"
          :disabled="store.exportState === 'pending' || (usesRange && !store.rangeValid)"
          data-test="report-export"
          @click="exportCsv"
        />
      </template>
    </AdminPageHeader>

    <div class="reports-page__tabs" role="tablist" :aria-label="t('reports.picker')">
      <button
        v-for="kind in reportKinds"
        :key="kind"
        type="button"
        role="tab"
        class="reports-page__tab"
        :class="{ 'reports-page__tab--active': store.kind === kind }"
        :aria-selected="store.kind === kind"
        :data-test="`report-tab-${kind}`"
        @click="pick(kind)"
      >
        {{ t(`reports.kinds.${kind}`) }}
      </button>
    </div>

    <section v-if="usesRange" class="reports-page__range" data-test="report-range">
      <div class="reports-page__presets">
        <button
          v-for="item in rangePresets"
          :key="item"
          type="button"
          class="reports-page__chip"
          :class="{ 'reports-page__chip--active': activePreset === item }"
          :aria-pressed="activePreset === item"
          :data-test="`report-preset-${item}`"
          @click="preset(item)"
        >
          {{ t(`reports.presets.${item}`) }}
        </button>
      </div>
      <form class="reports-page__dates" @submit.prevent="applyRange">
        <label class="reports-page__field">
          <span>{{ t('reports.from') }}</span>
          <input v-model="from" type="date" data-test="report-from">
        </label>
        <label class="reports-page__field">
          <span>{{ t('reports.to') }}</span>
          <input v-model="to" type="date" data-test="report-to">
        </label>
        <AppButton type="submit" :label="t('reports.apply')" :disabled="!draftValid" data-test="report-apply" />
      </form>
      <p v-if="!draftValid" class="reports-page__error" role="alert" data-test="report-range-invalid">
        <q-icon name="o_error" size="20px" />
        <span>{{ t('reports.rangeInvalid') }}</span>
      </p>
    </section>
    <p v-else class="reports-page__muted" data-test="report-as-of">{{ t('reports.asOfNow') }}</p>

    <p v-if="store.exportState === 'error' && store.exportErrorCode" class="reports-page__error" role="alert" data-test="report-export-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('reports.exportError', { reason: translateErrorCode(t, store.exportErrorCode) }) }}</span>
    </p>
    <p v-else-if="store.exportState === 'done'" class="reports-page__muted" role="status" data-test="report-export-done">
      <q-icon name="o_check_circle" size="20px" />
      <span>{{ t('reports.exported') }}</span>
    </p>

    <p v-if="store.state === 'loading'" class="reports-page__muted" data-test="report-loading">
      <q-spinner size="20px" />
      <span>{{ t('reports.loading') }}</span>
    </p>
    <div v-else-if="store.state === 'error' && store.errorCode" class="reports-page__error" role="alert" data-test="report-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ translateErrorCode(t, store.errorCode) }}</span>
      <AppButton variant="secondary" :label="t('reports.retry')" @click="store.load()" />
    </div>
    <template v-else-if="data">
      <EmptyState v-if="isEmpty" :text="t(data.kind === 'stock-valuation' ? 'reports.emptyStock' : data.kind === 'slow-movers' ? 'reports.emptySlow' : 'reports.empty')" data-test="report-empty" />

      <div v-if="data.kind === 'sales-by-day'" class="reports-page__table-wrap" data-test="report-sales-by-day">
        <table class="reports-page__table">
          <thead>
            <tr>
              <th scope="col">{{ t('reports.columns.date') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.sales') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.revenue') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.cost') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.margin') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in data.report.items" :key="row.date" data-test="report-row">
              <td>{{ row.date }}</td>
              <td class="reports-page__num">{{ row.sales_count }}</td>
              <td class="reports-page__num" data-test="cell-revenue">{{ money(row.revenue) }}</td>
              <td class="reports-page__num">{{ money(row.cost_known) }}</td>
              <td class="reports-page__num" data-test="cell-margin">
                <span>{{ money(row.margin) }}</span>
                <small v-if="row.lines_without_cost > 0" class="reports-page__hint" data-test="cell-without-cost">{{ t('reports.withoutCost', { count: row.lines_without_cost }) }}</small>
              </td>
            </tr>
          </tbody>
          <tfoot>
            <tr class="reports-page__total" data-test="report-total">
              <th scope="row">{{ t('reports.total') }}</th>
              <td class="reports-page__num">{{ data.report.totals.sales_count }}</td>
              <td class="reports-page__num" data-test="total-revenue">{{ money(data.report.totals.revenue) }}</td>
              <td class="reports-page__num">{{ money(data.report.totals.cost_known) }}</td>
              <td class="reports-page__num" data-test="total-margin">
                <span>{{ money(data.report.totals.margin) }}</span>
                <small v-if="data.report.totals.lines_without_cost > 0" class="reports-page__hint" data-test="total-without-cost">{{ t('reports.withoutCost', { count: data.report.totals.lines_without_cost }) }}</small>
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      <div v-else-if="data.kind === 'sales-by-category' && !isEmpty" class="reports-page__table-wrap" data-test="report-sales-by-category">
        <table class="reports-page__table">
          <thead>
            <tr>
              <th scope="col">{{ t('reports.columns.category') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.lines') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.revenue') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.margin') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in data.report.items" :key="row.category_id ?? 'none'" data-test="report-row">
              <td data-test="cell-name">{{ categoryName(row) }}</td>
              <td class="reports-page__num">{{ row.lines }}</td>
              <td class="reports-page__num" data-test="cell-revenue">{{ money(row.revenue) }}</td>
              <td class="reports-page__num" data-test="cell-margin">
                <span>{{ money(row.margin) }}</span>
                <small v-if="row.lines_without_cost > 0" class="reports-page__hint" data-test="cell-without-cost">{{ t('reports.withoutCost', { count: row.lines_without_cost }) }}</small>
              </td>
            </tr>
          </tbody>
          <tfoot>
            <tr class="reports-page__total" data-test="report-total">
              <th scope="row">{{ t('reports.total') }}</th>
              <td class="reports-page__num">{{ data.report.totals.lines }}</td>
              <td class="reports-page__num" data-test="total-revenue">{{ money(data.report.totals.revenue) }}</td>
              <td class="reports-page__num" data-test="total-margin">{{ money(data.report.totals.margin) }}</td>
            </tr>
          </tfoot>
        </table>
      </div>

      <div v-else-if="(data.kind === 'sales-by-product' || data.kind === 'top-sellers') && !isEmpty" class="reports-page__table-wrap" :data-test="`report-${data.kind}`">
        <table class="reports-page__table">
          <thead>
            <tr>
              <th scope="col">{{ t('reports.columns.product') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.qty') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.revenue') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.margin') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in data.report.items" :key="row.product_id" data-test="report-row">
              <td data-test="cell-name">{{ productName(row) }}</td>
              <td class="reports-page__num" data-test="cell-qty">{{ qty(row.qty, row.unit) }}</td>
              <td class="reports-page__num" data-test="cell-revenue">{{ money(row.revenue) }}</td>
              <td class="reports-page__num" data-test="cell-margin">
                <span>{{ money(row.margin) }}</span>
                <small v-if="row.lines_without_cost > 0" class="reports-page__hint" data-test="cell-without-cost">{{ t('reports.withoutCost', { count: row.lines_without_cost }) }}</small>
              </td>
            </tr>
          </tbody>
          <tfoot v-if="data.kind === 'sales-by-product'">
            <tr class="reports-page__total" data-test="report-total">
              <th scope="row">{{ t('reports.total') }}</th>
              <td class="reports-page__num">{{ plainQty(data.report.totals.qty) }}</td>
              <td class="reports-page__num" data-test="total-revenue">{{ money(data.report.totals.revenue) }}</td>
              <td class="reports-page__num" data-test="total-margin">{{ money(data.report.totals.margin) }}</td>
            </tr>
          </tfoot>
        </table>
      </div>

      <div v-else-if="data.kind === 'slow-movers' && !isEmpty" class="reports-page__table-wrap" data-test="report-slow-movers">
        <table class="reports-page__table">
          <thead>
            <tr>
              <th scope="col">{{ t('reports.columns.product') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.onHand') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.soldQty') }}</th>
              <th scope="col">{{ t('reports.columns.lastSold') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in data.report.items" :key="row.product_id" data-test="report-row">
              <td data-test="cell-name">{{ productName(row) }}</td>
              <td class="reports-page__num" data-test="cell-qty">{{ qty(row.on_hand, row.unit) }}</td>
              <td class="reports-page__num">{{ qty(row.sold_qty, row.unit) }}</td>
              <td data-test="cell-last-sold">{{ lastSold(row) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-else-if="data.kind === 'stock-valuation' && !isEmpty" class="reports-page__table-wrap" data-test="report-stock-valuation">
        <table class="reports-page__table">
          <thead>
            <tr>
              <th scope="col">{{ t('reports.columns.product') }}</th>
              <th scope="col">{{ t('reports.columns.category') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.onHand') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.lastCost') }}</th>
              <th scope="col" class="reports-page__num">{{ t('reports.columns.value') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in data.report.items" :key="row.product_id" data-test="report-row">
              <td data-test="cell-name">{{ productName(row) }}</td>
              <td>{{ categoryName(row) }}</td>
              <td class="reports-page__num" data-test="cell-qty">{{ qty(row.on_hand, row.unit) }}</td>
              <td class="reports-page__num">{{ money(row.last_cost) }}</td>
              <td class="reports-page__num" data-test="cell-value">{{ money(row.value) }}</td>
            </tr>
          </tbody>
          <tfoot>
            <tr class="reports-page__total" data-test="report-total">
              <th scope="row">{{ t('reports.total') }}</th>
              <td>{{ t('reports.products', { count: data.report.totals.products }) }}</td>
              <td />
              <td />
              <td class="reports-page__num" data-test="total-value">
                <span>{{ money(data.report.totals.value) }}</span>
                <small v-if="data.report.totals.products_without_cost > 0" class="reports-page__hint" data-test="total-without-cost">{{ t('reports.productsWithoutCost', { count: data.report.totals.products_without_cost }) }}</small>
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      <p v-if="store.moreFailed" class="reports-page__error" role="alert" data-test="report-more-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ t('reports.loadMoreError') }}</span>
      </p>
      <AppButton v-if="store.nextCursor !== null" variant="secondary" block :label="t('reports.loadMore')" :loading="store.loadingMore" :disabled="store.loadingMore" data-test="report-more" @click="store.loadMore()" />
    </template>
  </q-page>
</template>

<style scoped>
.reports-page { padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-4); }
.reports-page__tabs { display: flex; gap: var(--space-2); overflow-x: auto; scrollbar-width: none; padding-bottom: var(--space-1); }
.reports-page__tab, .reports-page__chip { flex: 0 0 auto; min-height: var(--touch); padding: 0 var(--space-4); border-radius: var(--radius-pill); border: 1px solid var(--line-strong); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-xs); font-weight: 700; cursor: pointer; white-space: nowrap; }
.reports-page__tab--active, .reports-page__chip--active { background: var(--ink); color: var(--ink-inverse); border-color: var(--ink); }
.reports-page__range { display: flex; flex-direction: column; gap: var(--space-3); }
.reports-page__presets { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.reports-page__dates { display: flex; flex-wrap: wrap; align-items: flex-end; gap: var(--space-3); }
.reports-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-xs); font-weight: 600; color: var(--ink-2); flex: 1 1 140px; }
.reports-page__field input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.reports-page__muted, .reports-page__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.reports-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.reports-page__error { color: var(--danger); }
.reports-page__table-wrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.reports-page__table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
.reports-page__table th { height: 44px; padding: 0 var(--space-3); background: var(--surface-2); color: var(--ink-2); font-weight: 600; text-align: left; white-space: nowrap; border-bottom: 1px solid var(--line-strong); }
.reports-page__table td { height: 48px; padding: 0 var(--space-3); white-space: nowrap; border-bottom: 1px solid var(--line); }
.reports-page__total th, .reports-page__total td { font-weight: 800; color: var(--ink); background: var(--surface-2); border-top: 1px solid var(--line-strong); }
.reports-page__num { text-align: right; font-variant-numeric: tabular-nums; }
.reports-page__hint { display: block; color: var(--ink-2); font-size: var(--text-xs); font-weight: 400; }
@media (max-width: 599px) {
  .reports-page { padding: var(--space-4); }
}
</style>
