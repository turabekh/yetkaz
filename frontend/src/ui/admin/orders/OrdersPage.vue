<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { adminOrderStatuses, orderSources, paymentMethods, type AdminOrderRow, type AdminOrderStatus, type PaymentStatus } from '../../../core/api/adminOrders'
import type { PaymentMethod } from '../../../core/api/orders'
import { telLink } from '../../../core/domain/adminOrders'
import { orderStatusLook } from '../../../core/domain/orders'
import { rangePresets, type RangePreset } from '../../../core/domain/reportRange'
import { searchDebounceMs } from '../../../core/domain/stockOverview'
import { parseOrdersRouteQuery } from '../../../core/domain/dashboard'
import { useAdminOrdersStore } from '../../../core/stores/adminOrders'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import { useFriendlyDate } from '../../base/friendlyDate'

const { t } = useI18n()
const friendly = useFriendlyDate()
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

const filtersOpen = ref(false)
const activeFilters = computed(() => [store.preset || store.from || store.to, store.source, store.paymentMethod, store.paymentStatus].filter(Boolean).length)

function chipLabel(status: AdminOrderStatus): string {
  return t('adminOrders.chip', { label: t(`adminOrders.status.${status}`), count: store.counts[status] ?? 0 })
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
    <AdminPageHeader :title="t('adminOrders.title')" />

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

    <div class="orders-page__search">
      <label class="orders-page__field orders-page__field--wide">
        <span class="orders-page__sr">{{ t('adminOrders.search') }}</span>
        <input type="search" :value="search" :placeholder="t('adminOrders.searchPlaceholder')" data-test="orders-search" @input="onSearch(($event.target as HTMLInputElement).value)">
      </label>
      <button type="button" class="orders-page__filter-toggle" :class="{ 'orders-page__filter-toggle--on': filtersOpen }" :aria-label="t('adminOrders.filters')" :aria-expanded="filtersOpen" aria-controls="orders-filters" data-test="orders-filter-toggle" @click="filtersOpen = !filtersOpen">
        <q-icon name="o_tune" size="24px" />
        <span v-if="activeFilters > 0" class="orders-page__badge" data-test="orders-filter-count">{{ activeFilters }}</span>
      </button>
    </div>

    <div v-show="filtersOpen" id="orders-filters" class="orders-page__filters" data-test="orders-filters">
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
    <ul v-else class="orders-page__list" data-test="orders-list">
      <li v-for="row in store.items" :key="row.id" class="orders-page__row" role="link" tabindex="0" data-test="order-row" @click="open(row)" @keydown.enter.self="open(row)">
        <div class="orders-page__line orders-page__line--head">
          <span class="orders-page__number" data-test="order-number">{{ t('adminOrders.number', { number: row.number }) }}</span>
          <StatusPill :tone="orderStatusLook(row.status).tone" :icon="orderStatusLook(row.status).icon" :label="t(`adminOrders.status.${row.status}`)" data-test="order-status" />
          <MoneyText class="orders-page__total" :amount="row.total" size="sm" data-test="order-total" />
        </div>
        <div class="orders-page__line" data-test="order-customer">
          <span class="orders-page__name">{{ row.customer.name ?? t('adminOrders.noName') }}</span>
          <a v-if="row.customer.phone" class="orders-page__phone" :href="telLink(row.customer.phone)" :aria-label="t('adminOrders.call', { phone: row.customer.phone })" data-test="order-phone" @click.stop @keydown.enter.stop>{{ row.customer.phone }}</a>
        </div>
        <div class="orders-page__line orders-page__line--meta">
          <span data-test="order-time">{{ friendly(row.placed_at) }}</span>
          <span data-test="order-items">{{ t('adminOrders.itemCount', { n: row.item_count }) }}</span>
          <span data-test="order-payment">{{ t(`adminOrders.paymentMethods.${row.payment_method}`) }}</span>
          <span v-if="row.payment_status === 'unpaid'" class="orders-page__unpaid" data-test="order-unpaid">
            <q-icon name="o_error_outline" size="16px" />
            <span>{{ t('adminOrders.paymentStatuses.unpaid') }}</span>
          </span>
          <q-icon v-else class="orders-page__paid" name="o_check_circle" size="16px" role="img" :aria-label="t('adminOrders.paymentStatuses.paid')" data-test="order-paid" />
        </div>
      </li>
    </ul>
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
.orders-page__search { display: flex; align-items: center; gap: var(--space-2); }
.orders-page__filter-toggle { position: relative; flex: none; width: var(--touch); height: var(--touch); display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); cursor: pointer; }
.orders-page__filter-toggle--on { border-color: var(--ink); background: var(--surface-2); }
.orders-page__badge { position: absolute; top: -6px; right: -6px; min-width: 20px; height: 20px; padding: 0 var(--space-1); display: inline-flex; align-items: center; justify-content: center; border-radius: var(--radius-pill); background: var(--primary); color: var(--ink-inverse); font-size: var(--text-xs); font-weight: 700; }
.orders-page__list { list-style: none; margin: 0; padding: 0; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); }
.orders-page__row { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-3); cursor: pointer; }
.orders-page__row + .orders-page__row { border-top: 1px solid var(--line); }
.orders-page__row:hover, .orders-page__row:focus-visible { background: var(--surface-2); outline: none; }
.orders-page__line { display: flex; align-items: center; gap: var(--space-2); min-width: 0; font-size: var(--text-sm); color: var(--ink); }
.orders-page__line--head { font-size: var(--text-md); }
.orders-page__total { margin-left: auto; font-weight: 700; }
.orders-page__name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.orders-page__phone { flex: none; margin: calc(var(--space-3) * -1) 0; padding: var(--space-3) var(--space-2); color: var(--info); font-variant-numeric: tabular-nums; text-decoration: none; }
.orders-page__line--meta { flex-wrap: wrap; column-gap: var(--space-3); color: var(--ink-2); font-size: var(--text-xs); }
.orders-page__unpaid { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--attention); font-weight: 700; }
.orders-page__paid { color: var(--primary); }
@media (max-width: 599px) {
  .orders-page { padding: var(--space-3) var(--space-4) var(--space-4); gap: var(--space-3); }
  .orders-page__chips { flex-wrap: nowrap; margin: 0 calc(var(--space-4) * -1); padding: 0 var(--space-4); overflow-x: auto; scrollbar-width: none; }
  .orders-page__chips::-webkit-scrollbar { display: none; }
  .orders-page__chip { flex: none; min-height: 40px; padding: 0 var(--space-3); white-space: nowrap; }
  .orders-page__filters { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .orders-page__field { min-width: 0; }
    .orders-page__field input, .orders-page__field select { min-height: 44px; font-size: var(--text-sm); }
}
</style>
