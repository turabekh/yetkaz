<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { dashboardRanges, type DashboardRange } from '../../core/api/dashboard'
import { dashboardRoles, hasAnyRole } from '../../core/auth/access'
import { dashboardLinks, durationMinutes, type StockAlertFilter } from '../../core/domain/dashboard'
import { friendlyDate } from '../../core/domain/friendlyDate'
import { useDashboardStore } from '../../core/stores/dashboard'
import { useFlagsStore } from '../../core/stores/flags'
import { useSessionStore } from '../../core/stores/session'
import AppButton from '../base/AppButton.vue'
import MoneyText from '../base/MoneyText.vue'
import HealthBadge from './HealthBadge.vue'
import StockAlertsWidget from './StockAlertsWidget.vue'

const { t } = useI18n()
const store = useDashboardStore()
const session = useSessionStore()
const flags = useFlagsStore()
const voiceOn = computed(() => flags.on('voice.orders'))

function dayText(day: string): string {
  const value = friendlyDate(`${day}T12:00:00+05:00`, new Date())
  const parts = day.split('-').map(Number)
  if (!value || parts.length !== 3) return day
  if (value.kind === 'today') return t('dashboard.periodToday')
  return t('dashboard.day', { day: parts[2], month: t(`dates.month.m${parts[1]}`) })
}

const periodText = computed(() => {
  const summary = store.summary
  if (!summary) return ''
  if (summary.from === summary.to) return dayText(summary.from)
  return t('dashboard.period', { from: dayText(summary.from), to: dayText(summary.to) })
})
const canSee = computed(() => hasAnyRole(session.roles, dashboardRoles))
const links = computed(() => (store.summary ? dashboardLinks(store.summary) : null))
const stockFilters: StockAlertFilter[] = ['low', 'out', 'negative']

function minutesText(seconds: number | null): string {
  const minutes = durationMinutes(seconds)
  return minutes === null ? t('dashboard.none') : t('dashboard.minutes', { n: minutes })
}

function stockCount(filter: StockAlertFilter): number {
  const summary = store.summary
  if (!summary) return 0
  return filter === 'low' ? summary.stock_low : filter === 'out' ? summary.stock_out : summary.stock_negative
}

function pickRange(range: DashboardRange) {
  void store.setRange(range)
}

onMounted(() => {
  if (canSee.value) void store.load()
})
</script>

<template>
  <q-page class="home-page">
    <h1 class="home-page__title">{{ t('dashboard.title') }}</h1>

    <section v-if="canSee" class="dash" data-test="dashboard">
      <div class="dash__toolbar">
        <div class="dash__ranges" role="group" :aria-label="t('dashboard.range')">
          <button
            v-for="range in dashboardRanges"
            :key="range"
            type="button"
            class="dash__range"
            :class="{ 'dash__range--active': store.range === range }"
            :aria-pressed="store.range === range"
            :data-test="`dash-range-${range}`"
            @click="pickRange(range)"
          >
            {{ t(`dashboard.ranges.${range}`) }}
          </button>
        </div>
        <span v-if="store.summary" class="dash__period" data-test="dash-period">{{ periodText }}</span>
      </div>

      <p v-if="store.state === 'loading' && !store.summary" class="dash__muted" data-test="dash-loading">
        <q-spinner size="20px" />
        <span>{{ t('dashboard.loading') }}</span>
      </p>
      <div v-else-if="store.state === 'error'" class="dash__error" role="alert" data-test="dash-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ t('dashboard.loadError') }}</span>
        <AppButton variant="secondary" :label="t('dashboard.retry')" @click="store.load()" />
      </div>
      <div v-else-if="store.summary && links" class="dash__grid" :aria-busy="store.state === 'loading'">
        <RouterLink :to="links.orders" class="dash__tile dash__tile--link" data-test="dash-orders">
          <span class="dash__label">{{ t('dashboard.orders') }}</span>
          <span class="dash__big" data-test="dash-orders-value">{{ store.summary.orders }}</span>
        </RouterLink>

        <div class="dash__tile" data-test="dash-revenue">
          <span class="dash__label">{{ t('dashboard.revenue') }}</span>
          <MoneyText :amount="store.summary.revenue_total" size="3xl" data-test="dash-revenue-total" />
          <RouterLink :to="links.revenueOnline" class="dash__subline" data-test="dash-revenue-online">
            <span>{{ t('dashboard.online') }}</span>
            <MoneyText :amount="store.summary.revenue_online" size="sm" />
          </RouterLink>
          <RouterLink :to="links.revenueInstore" class="dash__subline" data-test="dash-revenue-instore">
            <span>{{ t('dashboard.instore') }}</span>
            <MoneyText :amount="store.summary.revenue_instore" size="sm" />
          </RouterLink>
        </div>

        <RouterLink :to="links.pick" class="dash__tile dash__tile--link" data-test="dash-pick">
          <span class="dash__label">{{ t('dashboard.pickTime') }}</span>
          <span class="dash__big" data-test="dash-pick-value">{{ minutesText(store.summary.avg_pick_seconds) }}</span>
          <span class="dash__sub">{{ t('dashboard.ordersCount', { n: store.summary.pick_count }) }}</span>
        </RouterLink>

        <RouterLink :to="links.delivery" class="dash__tile dash__tile--link" data-test="dash-delivery">
          <span class="dash__label">{{ t('dashboard.deliveryTime') }}</span>
          <span class="dash__big" data-test="dash-delivery-value">{{ minutesText(store.summary.avg_delivery_seconds) }}</span>
          <span class="dash__sub">{{ t('dashboard.deliveriesCount', { n: store.summary.delivery_count }) }}</span>
        </RouterLink>

        <RouterLink v-if="voiceOn" :to="links.voice" class="dash__tile dash__tile--link" data-test="dash-voice">
          <span class="dash__label">{{ t('dashboard.voiceShare') }}</span>
          <span class="dash__big" data-test="dash-voice-value">{{ store.summary.voice_share === null ? t('dashboard.none') : t('dashboard.percent', { n: store.summary.voice_share }) }}</span>
          <span class="dash__sub">{{ t('dashboard.countOf', { count: store.summary.voice_orders, total: store.summary.orders }) }}</span>
        </RouterLink>
      </div>
    </section>

    <StockAlertsWidget>
      <div v-if="canSee && store.summary && links" class="dash__parts" data-test="dash-stock">
        <RouterLink v-for="filter in stockFilters" :key="filter" :to="links.stock(filter)" class="dash__part" :data-test="`dash-stock-${filter}`">
          <span class="dash__label">{{ t(`dashboard.${filter}`) }}</span>
          <span class="dash__mid">{{ stockCount(filter) }}</span>
        </RouterLink>
      </div>
    </StockAlertsWidget>
    <HealthBadge />
  </q-page>
</template>

<style scoped>
.home-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.home-page__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.dash { display: flex; flex-direction: column; gap: var(--space-4); }
.dash__toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3); }
.dash__ranges { display: flex; gap: var(--space-2); }
.dash__range { min-height: var(--touch); padding: 0 var(--space-4); border-radius: var(--radius-pill); border: 1px solid var(--line-strong); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-xs); font-weight: 700; cursor: pointer; }
.dash__range--active { background: var(--ink); color: var(--ink-inverse); border-color: var(--ink); }
.dash__period { color: var(--ink-2); font-size: var(--text-sm); }
.dash__grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: var(--space-3); }
.dash__tile { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); text-decoration: none; }
.dash__tile--link:hover, .dash__part:hover { border-color: var(--line-strong); }
.dash__label { color: var(--ink-2); font-size: var(--text-sm); }
.dash__big { font-size: var(--text-3xl); font-weight: 800; line-height: 38px; font-variant-numeric: tabular-nums; }
.dash__mid { font-size: var(--text-xl); font-weight: 700; font-variant-numeric: tabular-nums; }
.dash__sub { color: var(--ink-2); font-size: var(--text-xs); }
.dash__subline { min-height: var(--touch); display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; column-gap: var(--space-2); border-top: 1px solid var(--line); color: var(--ink-2); font-size: var(--text-xs); text-decoration: none; }
.dash__parts { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.dash__part { flex: 1 1 0; min-height: var(--touch); display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); color: var(--ink); text-decoration: none; }
.dash__muted, .dash__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.dash__muted { color: var(--ink-2); font-size: var(--text-sm); }
.dash__error { color: var(--danger); }
@media (max-width: 599px) {
  .dash { gap: var(--space-3); }
  .dash__grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-2); }
  .dash__tile { padding: var(--space-3); gap: var(--space-1); }
  .dash__big { font-size: var(--text-2xl); line-height: 30px; }
  .dash__range { min-height: 40px; }
}
</style>
