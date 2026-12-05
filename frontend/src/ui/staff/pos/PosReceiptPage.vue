<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { formatAuditTime } from '../../../core/domain/audit'
import { formatMoney } from '../../../core/domain/money'
import { formatQty } from '../../../core/domain/quantity'
import { translateErrorCode } from '../../../core/i18n/errors'
import type { ReceiptKind, ReceiptLine } from '../../../core/api/pos'
import { usePosDocsStore } from '../../../core/stores/posDocs'

const { t, locale } = useI18n()
const route = useRoute()
const docs = usePosDocsStore()

const kind = computed<ReceiptKind>(() => (route.params.kind === 'return' ? 'return' : 'sale'))
const id = computed(() => String(route.params.id ?? ''))
const receipt = computed(() => docs.receipt)
const time = computed(() => (receipt.value ? formatAuditTime(receipt.value.at, locale.value) : ''))
const errorText = computed(() => (docs.receiptError && docs.receiptError !== 'internal' ? translateErrorCode(t, docs.receiptError) : t('posDocs.loadError')))

function load() {
  void docs.loadReceipt(kind.value, id.value)
}
function nameOf(line: ReceiptLine) {
  return locale.value === 'ru' ? line.name_ru : line.name_uz
}
function qtyOf(line: ReceiptLine) {
  return formatQty(line.qty, t(`units.${line.unit}`))
}
function print() {
  window.print()
}
watch([kind, id], load, { immediate: true })
</script>

<template>
  <q-page class="pos-receipt">
    <div class="pos-receipt__actions no-print">
      <router-link :to="{ name: 'staff-pos' }" class="pos-receipt__link" data-test="back-to-till">{{ t('pos.backToTill') }}</router-link>
      <AppButton v-if="receipt" :label="t('posDocs.print')" icon="print" size="lg" data-test="receipt-print" @click="print" />
    </div>

    <p v-if="docs.receiptState === 'loading'" class="pos-receipt__hint no-print" data-test="receipt-loading">{{ t('posDocs.loading') }}</p>
    <div v-else-if="docs.receiptState === 'error'" class="no-print">
      <p class="pos-receipt__error" role="alert" data-test="receipt-error">{{ errorText }}</p>
      <AppButton :label="t('posDocs.retry')" variant="secondary" icon="refresh" @click="load" />
    </div>

    <article v-else-if="receipt" class="receipt" data-test="receipt">
      <h1 class="receipt__store" data-test="receipt-store">{{ receipt.store_name }}</h1>
      <p v-if="receipt.header" class="receipt__text" data-test="receipt-header">{{ receipt.header }}</p>
      <p class="receipt__strong" data-test="receipt-number">
        {{ receipt.kind === 'return'
          ? t('posDocs.returnNumber', { number: receipt.number, sale: receipt.sale_number ?? '' })
          : t('posDocs.saleNumber', { number: receipt.number }) }}
      </p>
      <p v-if="receipt.status === 'voided'" class="receipt__strong" data-test="receipt-voided">{{ t('posDocs.voided') }}</p>
      <p class="receipt__text" data-test="receipt-time">{{ time }}</p>
      <p v-if="receipt.cashier" class="receipt__text" data-test="receipt-cashier">{{ t('posDocs.cashier', { name: receipt.cashier }) }}</p>

      <ul class="receipt__lines">
        <li v-for="(line, index) in receipt.lines" :key="index" class="receipt__line" data-test="receipt-line">
          <span class="receipt__name">{{ nameOf(line) }}</span>
          <span class="receipt__row">
            <span>{{ t('posDocs.linePrice', { qty: qtyOf(line), price: formatMoney(line.unit_price, t('money.unit')) }) }}</span>
            <MoneyText :amount="line.line_total" size="sm" />
          </span>
        </li>
      </ul>

      <p class="receipt__row receipt__total" data-test="receipt-total">
        <span>{{ t(receipt.kind === 'return' ? 'posDocs.refundTotal' : 'posDocs.total') }}</span>
        <MoneyText :amount="receipt.total" size="md" />
      </p>
      <p v-for="payment in receipt.payments" :key="payment.method" class="receipt__row" data-test="receipt-payment">
        <span>{{ t(payment.method === 'card' ? 'posDocs.card' : 'posDocs.cash') }}</span>
        <MoneyText :amount="payment.amount" size="sm" />
      </p>
      <p v-if="receipt.cash_tendered !== null" class="receipt__row" data-test="receipt-tendered">
        <span>{{ t('posDocs.tendered') }}</span>
        <MoneyText :amount="receipt.cash_tendered" size="sm" />
      </p>
      <p v-if="receipt.change !== null" class="receipt__row" data-test="receipt-change">
        <span>{{ t('posDocs.change') }}</span>
        <MoneyText :amount="receipt.change" size="sm" />
      </p>
      <p v-if="receipt.footer" class="receipt__text receipt__footer" data-test="receipt-footer">{{ receipt.footer }}</p>
    </article>
  </q-page>
</template>

<style scoped>
.pos-receipt { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.pos-receipt__actions { display: flex; justify-content: space-between; align-items: center; gap: var(--space-3); }
.pos-receipt__link { min-height: var(--touch); display: inline-flex; align-items: center; color: var(--primary); font-weight: 600; }
.pos-receipt__hint { color: var(--ink-2); margin: 0; }
.pos-receipt__error { color: var(--danger); margin: 0; }
.receipt {
  width: 100%; max-width: 80mm; margin: 0 auto; padding: var(--space-3); background: var(--surface); color: var(--ink);
  font-size: var(--text-sm); line-height: 1.35; border: 1px dashed var(--line-strong);
}
.receipt p { margin: 0; }
.receipt__store { font-size: var(--text-md); font-weight: 700; text-align: center; margin: 0 0 var(--space-1); }
.receipt__text { text-align: center; white-space: pre-line; overflow-wrap: anywhere; }
.receipt__strong { text-align: center; font-weight: 700; }
.receipt__lines { list-style: none; margin: var(--space-2) 0; padding: var(--space-2) 0; border-top: 1px dashed var(--line-strong); border-bottom: 1px dashed var(--line-strong); }
.receipt__line { padding: var(--space-1) 0; }
.receipt__name { display: block; overflow-wrap: anywhere; }
.receipt__row { display: flex; justify-content: space-between; gap: var(--space-2); flex-wrap: wrap; }
.receipt__total { font-weight: 700; }
.receipt__footer { margin-top: var(--space-2); }
</style>

<style>
@media print {
  @page { size: 80mm auto; margin: 0; }
  body { background: transparent; }
  .q-header, .q-footer, .q-drawer, .q-drawer-container, nav, .no-print { display: none !important; }
  .q-page-container { padding: 0 !important; }
  .pos-receipt { padding: 0 !important; }
  .receipt { max-width: none !important; width: 100% !important; border: 0 !important; padding: 2mm !important; font-size: 11px !important; }
}
</style>
