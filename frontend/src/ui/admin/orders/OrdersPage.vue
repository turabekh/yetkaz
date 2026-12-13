<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { adminOrderStatuses, orderSources, paymentMethods, type AdminOrderRow, type AdminOrderStatus, type PaymentStatus } from '../../../core/api/adminOrders'
import type { PaymentMethod } from '../../../core/api/orders'
import { formatOrderDate, orderStatusLook } from '../../../core/domain/orders'
import { rangePresets, type RangePreset } from '../../../core/domain/reportRange'
import { searchDebounceMs } from '../../../core/domain/stockOverview'
import { parseOrdersRouteQuery } from '../../../core/domain/dashboard'
import { useAdminOrdersStore } from '../../../core/stores/adminOrders'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import DataTable, { type DataColumn } from '../../base/DataTable.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'

const { t, locale } = useI18n()
const router = useRouter()
const route = useRoute()
const routeFilters = parseOrdersRouteQuery(route.query)
const store = useAdminOrdersStore()
if (routeFilters) {
  store.applyRouteFilters(routeFilters)
  void router.replace({ name: 'admin-orders' })
}
const search = ref(store.q)
let timer: ReturnType<typeof setTimeout> | null = null
const paymentStatuses: PaymentStatus[] = ['unpaid', 'paid']

const columns = computed<DataColumn[]>(() => [
  { key: 'number', label: t('adminOrders.columns.number') },
  { key: 'time', label: t('adminOrders.columns.time') },
  { key: 'customer', label: t('adminOrders.columns.customer') },
  { key: 'items', label: t('adminOrders.columns.items'), numeric: true },
  { key: 'total', label: t('adminOrders.columns.total'), numeric: true },
  { key: 'status', label: t('adminOrders.columns.status') },
  { key: 'payment', label: t('adminOrders.columns.payment') }
])

function chipLabel(status: AdminOrderStatus): string {
  return t('adminOrders.chip', { label: t(`adminOrders.status.${status}`), count: store.counts[status] ?? 0 })
}

function customerText(row: AdminOrderRow): string {
  const name = row.customer.name ?? t('adminOrders.noName')
  return row.customer.phone ? t('adminOrders.customer', { name, phone: row.customer.phone }) : name
}

function paymentText(row: AdminOrderRow): string {
  return t('adminOrders.payment', { method: t(`adminOrders.paymentMethods.${row.payment_method}`), status: t(`adminOrders.paymentStatuses.${row.payment_status}`) })
}

function onSearch(value: string) {
  search.value = value
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => {
    timer = null
    void store.setSearch(search.value)
  }, searchDebounceMs)
}

const rangeValue = computed(() => store.preset ?? (store.from || store.to ? 'custom' : ''))

function onPreset(value: string) {
  if (value === 'custom') return
  void store.setPreset(value ? (value as RangePreset) : null)
}

function open(row: AdminOrderRow) {
  void router.push({ name: 'admin-order', params: { id: row.id } })
}

onMounted(() => {
  void store.load()
})

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <q-page class="orders-page">
    <AdminPageHeader :title="t('adminOrders.title')" :intro="t('adminOrders.intro')" />

    <div class="orders-page__chips" data-test="orders-chips">
      <button type="button" class="orders-page__chip" :class="{ 'orders-page__chip--active': store.statuses.length === 0 }" :aria-pressed="store.statuses.length === 0" data-test="orders-chip-all" @click="store.clearStatuses()">
        {{ t('adminOrders.allStatuses') }}
      </button>
      <button
        v-for="status in adminOrderStatuses"
        :key="status"
        type="button"
        class="orders-page__chip"
        :class="{ 'orders-page__chip--active': store.statuses.includes(status) }"
        :aria-pressed="store.statuses.includes(status)"
        :data-test="`orders-chip-${status}`"
        @click="store.toggleStatus(status)"
      >
        {{ chipLabel(status) }}
      </button>
    </div>

    <div class="orders-page__filters">
      <label class="orders-page__field orders-page__field--wide">
        <span class="orders-page__sr">{{ t('adminOrders.search') }}</span>
        <input type="search" :value="search" :placeholder="t('adminOrders.searchPlaceholder')" data-test="orders-search" @input="onSearch(($event.target as HTMLInputElement).value)">
      </label>
      <label class="orders-page__field">
        <span class="orders-page__sr">{{ t('adminOrders.period') }}</span>
        <select :value="rangeValue" data-test="orders-range" @change="onPreset(($event.target as HTMLSelectElement).value)">
          <option value="">{{ t('adminOrders.allDates') }}</option>
          <option v-if="!store.preset && (store.from || store.to)" value="custom" data-test="orders-range-custom">{{ t('dashboard.ordersRange', { from: store.from ?? t('adminOrders.none'), to: store.to ?? t('adminOrders.none') }) }}</option>
          <option v-for="preset in rangePresets" :key="preset" :value="preset">{{ t(`reports.presets.${preset}`) }}</option>
        </select>
      </label>
      <label class="orders-page__field">
        <span class="orders-page__sr">{{ t('adminOrders.source') }}</span>
        <select :value="store.source ?? ''" data-test="orders-source" @change="store.setSource(($event.target as HTMLSelectElement).value || null)">
          <option value="">{{ t('adminOrders.allSources') }}</option>
          <option v-for="source in orderSources" :key="source" :value="source">{{ t(`adminOrders.sources.${source}`) }}</option>
        </select>
      </label>
      <label class="orders-page__field">
        <span class="orders-page__sr">{{ t('adminOrders.paymentMethod') }}</span>
        <select :value="store.paymentMethod ?? ''" data-test="orders-payment-method" @change="store.setPaymentMethod((($event.target as HTMLSelectElement).value || null) as PaymentMethod | null)">
          <option value="">{{ t('adminOrders.allPaymentMethods') }}</option>
          <option v-for="method in paymentMethods" :key="method" :value="method">{{ t(`adminOrders.paymentMethods.${method}`) }}</option>
        </select>
      </label>
      <label class="orders-page__field">
        <span class="orders-page__sr">{{ t('adminOrders.paymentStatus') }}</span>
        <select :value="store.paymentStatus ?? ''" data-test="orders-payment-status" @change="store.setPaymentStatus((($event.target as HTMLSelectElement).value || null) as PaymentStatus | null)">
          <option value="">{{ t('adminOrders.allPaymentStatuses') }}</option>
          <option v-for="status in paymentStatuses" :key="status" :value="status">{{ t(`adminOrders.paymentStatuses.${status}`) }}</option>
        </select>
      </label>
    </div>

    <p v-if="store.state === 'loading' || store.state === 'idle'" class="orders-page__muted" data-test="orders-loading">
      <q-spinner size="20px" />
      <span>{{ t('adminOrders.loading') }}</span>
    </p>
    <div v-else-if="store.state === 'error'" class="orders-page__error" role="alert" data-test="orders-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('adminOrders.loadError') }}</span>
      <AppButton variant="secondary" :label="t('adminOrders.retry')" @click="store.load()" />
    </div>
    <EmptyState v-else-if="store.items.length === 0" :text="t('adminOrders.empty')" data-test="orders-empty" />
    <DataTable v-else stacked :columns="columns" :rows="store.items" @row-click="open">
      <template #cell-number="{ row }"><span class="orders-page__number" data-test="order-number">{{ t('adminOrders.number', { number: row.number }) }}</span></template>
      <template #cell-time="{ row }"><span data-test="order-time">{{ formatOrderDate(row.placed_at, locale) }}</span></template>
      <template #cell-customer="{ row }"><span data-test="order-customer">{{ customerText(row) }}</span></template>
      <template #cell-items="{ row }"><span data-test="order-items">{{ row.item_count }}</span></template>
      <template #cell-total="{ row }"><MoneyText :amount="row.total" size="sm" data-test="order-total" /></template>
      <template #cell-status="{ row }">
        <StatusPill :tone="orderStatusLook(row.status).tone" :icon="orderStatusLook(row.status).icon" :label="t(`adminOrders.status.${row.status}`)" data-test="order-status" />
      </template>
      <template #cell-payment="{ row }"><span data-test="order-payment">{{ paymentText(row) }}</span></template>
    </DataTable>
    <p v-if="store.moreFailed" class="orders-page__error" role="alert" data-test="orders-more-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('adminOrders.loadMoreError') }}</span>
    </p>
    <AppButton v-if="store.state === 'ready' && store.nextCursor !== null" variant="secondary" block :label="t('adminOrders.loadMore')" :loading="store.loadingMore" :disabled="store.loadingMore" data-test="orders-more" @click="store.loadMore()" />
  </q-page>
</template>

<style scoped>
.orders-page { padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-4); }
.orders-page__chips, .orders-page__filters { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.orders-page__chip { min-height: var(--touch); padding: 0 var(--space-4); border-radius: var(--radius-pill); border: 1px solid var(--line-strong); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-xs); font-weight: 700; cursor: pointer; }
.orders-page__chip--active { background: var(--ink); color: var(--ink-inverse); border-color: var(--ink); }
.orders-page__field { flex: 0 1 200px; display: flex; }
.orders-page__field--wide { flex: 1 1 240px; }
.orders-page__field input, .orders-page__field select { width: 100%; min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.orders-page__sr { position: absolute; white-space: nowrap; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.orders-page__muted, .orders-page__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.orders-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.orders-page__error { color: var(--danger); }
.orders-page__number { font-weight: 700; }
@media (max-width: 599px) {
  .orders-page { padding: var(--space-3) var(--space-4) var(--space-4); gap: var(--space-3); }
  .orders-page__chips { flex-wrap: nowrap; margin: 0 calc(var(--space-4) * -1); padding: 0 var(--space-4); overflow-x: auto; scrollbar-width: none; }
  .orders-page__chips::-webkit-scrollbar { display: none; }
  .orders-page__chip { flex: none; min-height: 40px; padding: 0 var(--space-3); white-space: nowrap; }
  .orders-page__filters { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .orders-page__field { min-width: 0; }
  .orders-page__field--wide { grid-column: 1 / -1; }
  .orders-page__field input, .orders-page__field select { min-height: 44px; font-size: var(--text-sm); }
}
</style>
