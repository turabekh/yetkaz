<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { formatAuditTime } from '../../../core/domain/audit'
import { translateErrorCode } from '../../../core/i18n/errors'
import { usePosDocsStore } from '../../../core/stores/posDocs'

const { t, locale } = useI18n()
const route = useRoute()
const docs = usePosDocsStore()
const id = computed(() => String(route.params.id ?? ''))
const report = computed(() => docs.report)
const errorText = computed(() => (docs.reportError && docs.reportError !== 'internal' ? translateErrorCode(t, docs.reportError) : t('posDocs.loadError')))
const moneyRows = computed(() => {
  const r = report.value
  if (!r) return []
  return [
    { key: 'openingCash', amount: r.opening_cash },
    { key: 'cashSales', amount: r.cash_sales },
    { key: 'cardSales', amount: r.card_sales },
    { key: 'cashRefunds', amount: r.cash_refunds },
    { key: 'cardRefunds', amount: r.card_refunds },
    { key: 'expected', amount: r.expected_cash }
  ]
})

function load() {
  void docs.loadReport(id.value)
}
watch(id, load, { immediate: true })
</script>

<template>
  <q-page class="pos-report">
    <h1 class="pos-report__title">{{ t('posDocs.reportTitle') }}</h1>

    <p v-if="docs.reportState === 'loading'" class="pos-report__hint" data-test="report-loading">{{ t('posDocs.loading') }}</p>
    <div v-else-if="docs.reportState === 'error'">
      <p class="pos-report__error" role="alert" data-test="report-error">{{ errorText }}</p>
      <AppButton :label="t('posDocs.retry')" variant="secondary" icon="refresh" @click="load" />
    </div>

    <template v-else-if="report">
      <p class="pos-report__who" data-test="report-cashier">{{ t('posDocs.cashier', { name: report.cashier_username ?? t('posDocs.unknownCashier') }) }}</p>
      <p class="pos-report__status" :data-test="`report-status-${report.shift.status}`">
        <q-icon :name="report.shift.status === 'open' ? 'lock_open' : 'lock'" size="18px" />
        {{ t(report.shift.status === 'open' ? 'posDocs.shiftOpen' : 'posDocs.shiftClosed') }}
      </p>
      <dl class="pos-report__grid">
        <dt>{{ t('posDocs.openedAt') }}</dt>
        <dd>{{ formatAuditTime(report.shift.opened_at, locale) }}</dd>
        <template v-if="report.shift.closed_at">
          <dt>{{ t('posDocs.closedAt') }}</dt>
          <dd>{{ formatAuditTime(report.shift.closed_at, locale) }}</dd>
        </template>
        <template v-for="row in moneyRows" :key="row.key">
          <dt>{{ t(`posDocs.${row.key}`) }}</dt>
          <dd><MoneyText :amount="row.amount" :data-test="`report-${row.key}`" /></dd>
        </template>
        <dt>{{ t('posDocs.counted') }}</dt>
        <dd data-test="report-counted">
          <MoneyText v-if="report.closing_cash !== null" :amount="report.closing_cash" />
          <span v-else>{{ t('posDocs.notCounted') }}</span>
        </dd>
        <dt>{{ t('posDocs.difference') }}</dt>
        <dd data-test="report-difference">
          <MoneyText v-if="report.difference !== null" :amount="report.difference" size="lg" />
          <span v-else>{{ t('posDocs.notCounted') }}</span>
        </dd>
        <dt>{{ t('posDocs.salesCount') }}</dt>
        <dd data-test="report-sales-count">{{ report.sales_count }}</dd>
        <dt>{{ t('posDocs.returnsCount') }}</dt>
        <dd data-test="report-returns-count">{{ report.returns_count }}</dd>
        <dt>{{ t('posDocs.voidedCount') }}</dt>
        <dd data-test="report-voided-count">{{ report.voided_count }}</dd>
      </dl>
    </template>

    <router-link :to="{ name: 'staff-pos-shifts' }" class="pos-report__link" data-test="back-to-shifts">{{ t('posDocs.backToShifts') }}</router-link>
  </q-page>
</template>

<style scoped>
.pos-report { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.pos-report__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.pos-report__hint { color: var(--ink-2); margin: 0; }
.pos-report__error { color: var(--danger); margin: 0; }
.pos-report__who { font-weight: 600; margin: 0; }
.pos-report__status { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--ink-2); margin: 0; }
.pos-report__grid { display: grid; grid-template-columns: 1fr auto; gap: var(--space-2) var(--space-4); margin: 0; align-items: baseline; }
.pos-report__grid dd { margin: 0; text-align: right; }
.pos-report__link { min-height: var(--touch); display: inline-flex; align-items: center; color: var(--primary); font-weight: 600; }
</style>
