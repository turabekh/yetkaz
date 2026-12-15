<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ExpiringAlert, LowStockAlert } from '../../core/api/stockAlerts'
import type { ProductUnit } from '../../core/api/products'
import { alertRowLimit, expiryMessage, formatExpiryDate } from '../../core/domain/stockAlerts'
import { qtyText, showsUnit, stockStatusView } from '../../core/domain/stockOverview'
import { useStockAlertsStore } from '../../core/stores/stockAlerts'
import AppButton from '../base/AppButton.vue'
import { useFriendlyDate } from '../base/friendlyDate'
import EmptyState from '../base/EmptyState.vue'
import StatusPill from '../base/StatusPill.vue'

const { t, locale } = useI18n()
const store = useStockAlertsStore()
const friendly = useFriendlyDate()

const lowRows = computed(() => store.low.slice(0, alertRowLimit))
const expiringRows = computed(() => store.expiring.slice(0, alertRowLimit))

function name(item: LowStockAlert | ExpiringAlert): string {
  return locale.value === 'ru' ? item.name_ru || item.name_uz : item.name_uz
}

function qty(value: string, unit: ProductUnit): string {
  if (!showsUnit(value, unit)) return qtyText(value)
  return t('stockOverview.qty', { qty: qtyText(value), unit: t(`stockOverview.units.${unit}`) })
}

function expiryText(item: ExpiringAlert): string {
  const message = expiryMessage(item)
  return t(message.key, { count: message.count }, message.count)
}

onMounted(() => {
  void store.load()
})

onBeforeUnmount(() => {
  store.stopPolling()
})
</script>

<template>
  <section class="stock-alerts" data-test="stock-alerts">
    <header class="stock-alerts__head">
      <h2 class="stock-alerts__title">{{ t('stockAlerts.title') }}</h2>
      <button type="button" class="stock-alerts__run" :aria-label="t('stockAlerts.runNow')" :aria-busy="store.running" :disabled="store.running" data-test="alerts-run" @click="store.runNow()">
        <q-spinner v-if="store.running" size="20px" />
        <q-icon v-else name="o_refresh" size="24px" />
      </button>
    </header>
    <slot />
    <p v-if="store.runResult === 'queued'" class="stock-alerts__muted" role="status" data-test="alerts-run-result">{{ t('stockAlerts.queued') }}</p>
    <p v-else-if="store.runResult === 'alreadyQueued'" class="stock-alerts__muted" role="status" data-test="alerts-run-result">{{ t('stockAlerts.alreadyQueued') }}</p>
    <p v-else-if="store.runResult === 'failed'" class="stock-alerts__error" role="alert" data-test="alerts-run-result">{{ t('stockAlerts.runFailed') }}</p>

    <p v-if="store.state === 'loading' || store.state === 'idle'" class="stock-alerts__muted" data-test="alerts-loading">
      <q-spinner size="20px" />
      <span>{{ t('stockAlerts.loading') }}</span>
    </p>
    <div v-else-if="store.state === 'error'" class="stock-alerts__error" role="alert" data-test="alerts-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('stockAlerts.loadError') }}</span>
      <AppButton variant="secondary" :label="t('stockAlerts.retry')" data-test="alerts-retry" @click="store.load()" />
    </div>
    <EmptyState v-else-if="store.run === null" :text="t('stockAlerts.noRun')" data-test="alerts-empty" />
    <template v-else>
      <p class="stock-alerts__muted stock-alerts__muted--small" data-test="alerts-generated">{{ t('stockAlerts.generatedAt', { time: friendly(store.run.generated_at) }) }}</p>
      <div class="stock-alerts__cards">
        <article class="stock-alerts__card" data-test="alerts-low">
          <header class="stock-alerts__card-head">
            <h3 class="stock-alerts__card-title">{{ t('stockAlerts.low') }}</h3>
            <span class="stock-alerts__count" data-test="alerts-low-count">{{ store.run.low_count }}</span>
          </header>
          <p v-if="lowRows.length === 0" class="stock-alerts__muted" data-test="alerts-low-empty">{{ t('stockAlerts.lowEmpty') }}</p>
          <ul v-else class="stock-alerts__list">
            <li v-for="item in lowRows" :key="item.product_id" class="stock-alerts__row" data-test="alerts-low-row">
              <router-link class="stock-alerts__name" :to="{ name: 'admin-stock-history', params: { productId: item.product_id } }" data-test="alerts-name">{{ name(item) }}</router-link>
              <span class="stock-alerts__qty" data-test="alerts-low-qty">{{ t('stockAlerts.availableOf', { available: qty(item.available, item.unit), threshold: qty(item.threshold, item.unit) }) }}</span>
              <StatusPill :tone="stockStatusView[item.status].tone" :icon="stockStatusView[item.status].icon" :label="t(`stockOverview.status.${item.status}`)" data-test="alerts-low-status" />
            </li>
          </ul>
          <router-link class="stock-alerts__all" :to="{ name: 'admin-stock' }" data-test="alerts-show-all">{{ t('stockAlerts.showAll') }}</router-link>
        </article>
        <article class="stock-alerts__card" data-test="alerts-expiring">
          <header class="stock-alerts__card-head">
            <h3 class="stock-alerts__card-title">{{ t('stockAlerts.expiring') }}</h3>
            <span class="stock-alerts__count" data-test="alerts-expiring-count">{{ store.run.expiring_count }}</span>
          </header>
          <p v-if="expiringRows.length === 0" class="stock-alerts__muted" data-test="alerts-expiring-empty">{{ t('stockAlerts.expiringEmpty') }}</p>
          <ul v-else class="stock-alerts__list">
            <li v-for="item in expiringRows" :key="`${item.product_id}-${item.expiry_date}`" class="stock-alerts__row" data-test="alerts-expiring-row">
              <router-link class="stock-alerts__name" :to="{ name: 'admin-stock-history', params: { productId: item.product_id } }" data-test="alerts-name">{{ name(item) }}</router-link>
              <span class="stock-alerts__qty" data-test="alerts-expiring-qty">{{ t('stockAlerts.batch', { qty: qty(item.qty, item.unit), date: formatExpiryDate(item.expiry_date, locale) }) }}</span>
              <StatusPill
                :tone="item.days_left < 0 ? 'danger' : 'attention'"
                :icon="item.days_left < 0 ? 'o_report' : 'o_schedule'"
                :label="expiryText(item)"
                data-test="alerts-expiring-status"
              />
            </li>
          </ul>
        </article>
      </div>
    </template>
  </section>
</template>

<style scoped>
.stock-alerts { display: flex; flex-direction: column; gap: var(--space-3); margin-bottom: var(--space-4); }
.stock-alerts__head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); flex-wrap: wrap; }
.stock-alerts__title { font-size: var(--text-lg); margin: 0; }
.stock-alerts__run { flex: none; width: var(--touch); height: var(--touch); display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); cursor: pointer; }
.stock-alerts__run:disabled { cursor: default; color: var(--ink-2); }
.stock-alerts__muted--small { font-size: var(--text-xs); }
.stock-alerts__cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: var(--space-3); }
.stock-alerts__card { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-4); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.stock-alerts__card-head { display: flex; align-items: center; justify-content: space-between; }
.stock-alerts__card-title { font-size: var(--text-md); font-weight: 700; margin: 0; }
.stock-alerts__count { font-size: var(--text-2xl); font-weight: 800; font-variant-numeric: tabular-nums; }
.stock-alerts__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.stock-alerts__row { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; min-height: var(--touch); border-bottom: 1px solid var(--line); }
.stock-alerts__name { flex: 1 1 140px; color: var(--ink); font-weight: 700; text-decoration: none; }
.stock-alerts__name:hover { color: var(--primary); }
.stock-alerts__qty { font-size: var(--text-sm); color: var(--ink-2); font-variant-numeric: tabular-nums; }
.stock-alerts__all { display: inline-flex; align-items: center; min-height: var(--touch); color: var(--primary); font-weight: 700; text-decoration: none; }
.stock-alerts__muted, .stock-alerts__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; font-size: var(--text-sm); }
.stock-alerts__muted { color: var(--ink-2); }
.stock-alerts__error { color: var(--danger); }
</style>
