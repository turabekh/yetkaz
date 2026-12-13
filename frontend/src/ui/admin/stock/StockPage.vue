<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { isStockFilter, stockFilters, type StockFilter, type StockRow } from '../../../core/api/stockOverview'
import { categoryOptions } from '../../../core/domain/categoryTree'
import { qtyText, searchDebounceMs, showsUnit, stockStatusView } from '../../../core/domain/stockOverview'
import { formatMoneyAmount } from '../../../core/domain/money'
import { useCategoriesStore } from '../../../core/stores/categories'
import { useStockOverviewStore } from '../../../core/stores/stockOverview'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'

const { t, locale } = useI18n()
const router = useRouter()
const route = useRoute()
const store = useStockOverviewStore()
const categories = useCategoriesStore()
const search = ref(store.q)
let timer: ReturnType<typeof setTimeout> | null = null

const options = computed(() => categoryOptions(categories.items))

function chipLabel(filter: StockFilter): string {
  const label = t(`stockOverview.filters.${filter}`)
  const summary = store.summary
  if (filter === 'all' || !summary) return label
  return t('stockOverview.filterCount', { label, count: summary[filter] })
}

function name(row: StockRow): string {
  return locale.value === 'ru' ? row.name_ru || row.name_uz : row.name_uz
}

function qty(value: string | null, row: StockRow): string {
  if (value === null) return t('stockOverview.none')
  if (!showsUnit(value, row.unit)) return qtyText(value)
  return t('stockOverview.qty', { qty: qtyText(value), unit: t(`stockOverview.units.${row.unit}`) })
}

function onSearch(value: string) {
  search.value = value
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => {
    timer = null
    void store.setSearch(search.value)
  }, searchDebounceMs)
}

function onCategory(value: string) {
  void store.setCategory(value || null)
}

function openHistory(row: StockRow) {
  void router.push({ name: 'admin-stock-history', params: { productId: row.product_id } })
}

onMounted(() => {
  const requested = route.query.filter
  if (typeof requested === 'string' && isStockFilter(requested)) store.filter = requested
  void store.load()
  void categories.load()
})

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <q-page class="stock-page">
    <AdminPageHeader :title="t('stockOverview.title')">
      <template #action>
        <AppButton variant="secondary" :label="t('stockOverview.writeOff')" data-test="stock-writeoff" @click="router.push({ name: 'admin-stock-adjust' })" />
        <AppButton variant="secondary" :label="t('stockOverview.stocktake')" data-test="stock-stocktake" @click="router.push({ name: 'admin-stocktakes' })" />
        <AppButton icon="o_add" :label="t('stockOverview.receive')" data-test="stock-receive" @click="router.push({ name: 'admin-receipts' })" />
      </template>
    </AdminPageHeader>

    <section v-if="store.summary" class="stock-page__tiles" data-test="stock-tiles">
      <div class="stock-page__tile">
        <span class="stock-page__tile-label">{{ t('stockOverview.tiles.products') }}</span>
        <span class="stock-page__tile-value" data-test="tile-products">{{ store.summary.products }}</span>
      </div>
      <div class="stock-page__tile">
        <span class="stock-page__tile-label">{{ t('stockOverview.tiles.low') }}</span>
        <span class="stock-page__tile-value stock-page__tile-value--attention" data-test="tile-low">{{ store.summary.low }}</span>
      </div>
      <div class="stock-page__tile">
        <span class="stock-page__tile-label">{{ t('stockOverview.tiles.out') }}</span>
        <span class="stock-page__tile-value stock-page__tile-value--danger" data-test="tile-out">{{ store.summary.out }}</span>
      </div>
      <div class="stock-page__tile">
        <span class="stock-page__tile-label">{{ t('stockOverview.tiles.value') }}</span>
        <MoneyText class="stock-page__tile-money" :amount="store.summary.stock_value" size="xl" data-test="tile-value" />
        <span v-if="store.summary.products_without_cost > 0" class="stock-page__muted" data-test="tile-without-cost">{{ t('stockOverview.withoutCost', { count: store.summary.products_without_cost }) }}</span>
      </div>
    </section>

    <div class="stock-page__filters">
      <button
        v-for="filter in stockFilters"
        :key="filter"
        type="button"
        class="stock-page__chip"
        :class="{ 'stock-page__chip--active': store.filter === filter }"
        :aria-pressed="store.filter === filter"
        :data-test="`stock-chip-${filter}`"
        @click="store.setFilter(filter)"
      >
        {{ chipLabel(filter) }}
      </button>
      <label class="stock-page__search">
        <span class="stock-page__sr">{{ t('stockOverview.search') }}</span>
        <input type="search" :value="search" :placeholder="t('stockOverview.searchPlaceholder')" data-test="stock-search" @input="onSearch(($event.target as HTMLInputElement).value)">
      </label>
      <label class="stock-page__search stock-page__search--narrow">
        <span class="stock-page__sr">{{ t('stockOverview.category') }}</span>
        <select :value="store.categoryId ?? ''" data-test="stock-category" @change="onCategory(($event.target as HTMLSelectElement).value)">
          <option value="">{{ t('stockOverview.allCategories') }}</option>
          <option v-for="option in options" :key="option.id" :value="option.id">{{ option.label }}</option>
        </select>
      </label>
    </div>

    <p v-if="store.state === 'loading' || store.state === 'idle'" class="stock-page__muted" data-test="stock-loading">
      <q-spinner size="20px" />
      <span>{{ t('stockOverview.loading') }}</span>
    </p>
    <div v-else-if="store.state === 'error'" class="stock-page__error" role="alert" data-test="stock-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('stockOverview.loadError') }}</span>
      <AppButton variant="secondary" :label="t('stockOverview.retry')" @click="store.load()" />
    </div>
    <EmptyState v-else-if="store.items.length === 0" :text="t('stockOverview.empty')" data-test="stock-empty" />
    <div v-else class="stock-page__table-wrap">
      <table class="stock-page__table">
        <thead>
          <tr>
            <th scope="col">{{ t('stockOverview.columns.product') }}</th>
            <th scope="col">{{ t('stockOverview.columns.shelf') }}</th>
            <th scope="col" class="stock-page__num">{{ t('stockOverview.columns.onHand') }}</th>
            <th scope="col" class="stock-page__num">{{ t('stockOverview.columns.reserved') }}</th>
            <th scope="col" class="stock-page__num">{{ t('stockOverview.columns.available') }}</th>
            <th scope="col" class="stock-page__num">{{ t('stockOverview.columns.threshold') }}</th>
            <th scope="col" class="stock-page__num">{{ t('stockOverview.columns.value') }}</th>
            <th scope="col">{{ t('stockOverview.columns.status') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in store.items" :key="row.product_id" class="stock-page__row" data-test="stock-row" @click="openHistory(row)">
            <td class="stock-page__name">
              <router-link :to="{ name: 'admin-stock-history', params: { productId: row.product_id } }" data-test="stock-name" @click.stop>{{ name(row) }}</router-link>
            </td>
            <td :data-label="t('stockOverview.columns.shelf')" data-test="stock-shelf">{{ row.shelf_location ?? t('stockOverview.none') }}</td>
            <td class="stock-page__num" :data-label="t('stockOverview.columns.onHand')" data-test="stock-on-hand">{{ qty(row.on_hand, row) }}</td>
            <td class="stock-page__num" :data-label="t('stockOverview.columns.reserved')" data-test="stock-reserved">{{ qty(row.reserved, row) }}</td>
            <td class="stock-page__num" :data-label="t('stockOverview.columns.available')" data-test="stock-available">{{ qty(row.available, row) }}</td>
            <td class="stock-page__num" :data-label="t('stockOverview.columns.threshold')" data-test="stock-threshold">{{ qty(row.effective_threshold, row) }}</td>
            <td class="stock-page__num" :data-label="t('stockOverview.columns.value')" data-test="stock-value">{{ row.value === null ? t('stockOverview.none') : formatMoneyAmount(row.value) }}</td>
            <td :data-label="t('stockOverview.columns.status')">
              <StatusPill :tone="stockStatusView[row.status].tone" :icon="stockStatusView[row.status].icon" :label="t(`stockOverview.status.${row.status}`)" data-test="stock-status" />
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="store.moreFailed" class="stock-page__error" role="alert" data-test="stock-more-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('stockOverview.loadMoreError') }}</span>
    </p>
    <AppButton v-if="store.state === 'ready' && store.nextCursor !== null" variant="secondary" block :label="t('stockOverview.loadMore')" :loading="store.loadingMore" :disabled="store.loadingMore" data-test="stock-more" @click="store.loadMore()" />
    <p class="stock-page__muted" data-test="stock-footnote">{{ t('stockOverview.footnote') }}</p>
  </q-page>
</template>

<style scoped>
.stock-page { padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-4); }
.stock-page__tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: var(--space-3); }
.stock-page__tile { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-4); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.stock-page__tile-label { font-size: var(--text-xs); font-weight: 600; color: var(--ink-2); }
.stock-page__tile-value { font-size: var(--text-3xl); font-weight: 800; font-variant-numeric: tabular-nums; }
.stock-page__tile-value--attention { color: var(--attention); }
.stock-page__tile-value--danger { color: var(--danger); }
.stock-page__filters { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.stock-page__chip { min-height: var(--touch); padding: 0 var(--space-4); border-radius: var(--radius-pill); border: 1px solid var(--line-strong); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-xs); font-weight: 700; cursor: pointer; }
.stock-page__chip--active { background: var(--ink); color: var(--ink-inverse); border-color: var(--ink); }
.stock-page__search { flex: 1 1 220px; display: flex; }
.stock-page__search--narrow { flex: 0 1 220px; }
.stock-page__search input, .stock-page__search select { width: 100%; min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.stock-page__sr { position: absolute; white-space: nowrap; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.stock-page__muted, .stock-page__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.stock-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.stock-page__error { color: var(--danger); }
.stock-page__table-wrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.stock-page__table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
.stock-page__table th { height: 44px; padding: 0 var(--space-3); background: var(--surface-2); color: var(--ink-2); font-weight: 600; text-align: left; white-space: nowrap; border-bottom: 1px solid var(--line-strong); }
.stock-page__table td { height: 48px; padding: 0 var(--space-3); white-space: nowrap; border-bottom: 1px solid var(--line); }
.stock-page__row { cursor: pointer; }
.stock-page__row:hover { background: var(--surface-2); }
.stock-page__name a { color: var(--ink); font-weight: 700; text-decoration: none; }
.stock-page__name a:hover { color: var(--primary); }
.stock-page__num { text-align: right; font-variant-numeric: tabular-nums; }
@media (max-width: 599px) {
  .stock-page { padding: var(--space-3) var(--space-4) var(--space-4); gap: var(--space-3); }
  .stock-page__tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-2); }
  .stock-page__tile { padding: var(--space-3); }
  .stock-page__tile-value { font-size: var(--text-xl); line-height: 26px; }
  .stock-page__filters { gap: var(--space-2); }
  .stock-page__chip { min-height: 40px; padding: 0 var(--space-3); }
  .stock-page__search, .stock-page__search--narrow { flex: 1 1 100%; }
  .stock-page__table thead { display: none; }
  .stock-page__table, .stock-page__table tbody { display: block; }
  .stock-page__row { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-2) var(--space-3); padding: var(--space-3); border-bottom: 1px solid var(--line); }
  .stock-page__table td { height: auto; display: flex; flex-direction: column; align-items: flex-start; gap: 2px; min-width: 0; border: 0; padding: 0; white-space: normal; text-align: left; }
  .stock-page__table td[data-label]::before { content: attr(data-label); color: var(--ink-2); font-size: var(--text-xs); line-height: 14px; }
  .stock-page__table td.stock-page__name { grid-column: 1 / 3; grid-row: 1; justify-content: center; font-size: var(--text-md); }
  .stock-page__table td[data-label]:last-child { grid-column: 3; grid-row: 1; align-items: flex-end; justify-content: center; }
  .stock-page__table td[data-label]:last-child::before { content: none; }
  .stock-page__tile-value { font-size: var(--text-lg); line-height: 24px; overflow-wrap: anywhere; }
}
</style>
