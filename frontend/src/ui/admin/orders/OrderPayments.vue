<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Payment } from '../../../core/api/payments'
import { reasonMax, reasonValid } from '../../../core/domain/adminOrders'
import { formatOrderDate } from '../../../core/domain/orders'
import { formatMoney } from '../../../core/domain/money'
import { isRefund } from '../../../core/domain/orderCancel'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'
import AppButton from '../../base/AppButton.vue'
import AppCard from '../../base/AppCard.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'

const { t, locale } = useI18n()
const store = useAdminOrderStore()
const payments = computed<Payment[]>(() => store.order?.payments ?? [])
const voiding = ref<string | null>(null)
const reason = ref('')

function openVoid(id: string) {
  voiding.value = id
  reason.value = ''
}

async function confirmVoid() {
  if (voiding.value && (await store.voidPayment(voiding.value, reason.value))) voiding.value = null
}
</script>

<template>
  <AppCard v-if="store.order" :title="t('payments.order.title')" data-test="order-payments">
    <dl v-if="store.order.amount_due !== undefined" class="order-payments__grid" data-test="payments-summary">
      <dt>{{ t('payments.order.paid') }}</dt><dd><MoneyText :amount="store.order.amount_paid ?? 0" data-test="summary-paid" /></dd>
      <dt>{{ t('payments.order.due') }}</dt><dd><MoneyText :amount="store.order.amount_due" data-test="summary-due" /></dd>
      <template v-if="(store.order.overpaid ?? 0) > 0"><dt>{{ t('payments.order.overpaid') }}</dt><dd><StatusPill tone="attention" icon="o_add_circle" :label="t('payments.order.overpaid')" /> <MoneyText :amount="store.order.overpaid ?? 0" data-test="summary-overpaid" /></dd></template>
    </dl>
    <p v-if="payments.length === 0" class="order-payments__muted" data-test="payments-empty">{{ t('payments.order.empty') }}</p>
    <ul v-else class="order-payments__list">
      <li v-for="payment in payments" :key="payment.id" class="order-payments__row" :data-test="`payment-${payment.id}`">
        <div class="order-payments__head">
          <span class="order-payments__strong">{{ t(`payments.method.${payment.method}`) }}</span>
          <span v-if="isRefund(payment)" class="order-payments__strong" data-test="payment-refund-amount">{{ t('payments.order.refundAmount', { amount: formatMoney(payment.amount, t('money.unit')) }) }}</span>
          <MoneyText v-else :amount="payment.amount" />
          <StatusPill v-if="isRefund(payment)" tone="attention" icon="o_undo" :label="t('payments.order.refunded')" data-test="payment-kind" />
          <StatusPill :tone="payment.status === 'received' ? 'done' : 'neutral'" :icon="payment.status === 'received' ? 'o_check_circle' : 'o_block'" :label="t(`payments.status.${payment.status}`)" data-test="payment-status" />
        </div>
        <p class="order-payments__muted">{{ t('payments.order.receivedBy', { name: payment.received_by?.name ?? t('payments.noName'), time: formatOrderDate(payment.received_at, locale) }) }}</p>
        <p v-if="payment.note" class="order-payments__muted">{{ t('payments.order.note', { note: payment.note }) }}</p>
        <p v-if="payment.status === 'voided'" class="order-payments__muted" data-test="payment-void-reason">{{ t('payments.order.voidReason', { reason: payment.void_reason ?? '' }) }}</p>
        <div v-if="payment.status === 'received' && payment.method === 'transfer' && !isRefund(payment) && voiding === payment.id" class="order-payments__panel" data-test="void-panel">
          <label class="order-payments__field">
            <span>{{ t('payments.order.voidLabel') }}</span>
            <textarea v-model="reason" rows="2" :maxlength="reasonMax" data-test="void-reason" />
          </label>
          <div class="order-payments__buttons">
            <AppButton variant="quiet" type="button" :label="t('payments.cancel')" :disabled="store.pending" data-panel-dismiss @click="voiding = null" />
            <AppButton variant="danger" type="button" :label="t('payments.order.voidConfirm')" :disabled="store.pending || !reasonValid(reason)" :loading="store.pendingAction === 'void_payment'" data-test="void-confirm" @click="confirmVoid()" />
          </div>
        </div>
        <AppButton v-else-if="payment.status === 'received' && payment.method === 'transfer' && !isRefund(payment)" variant="secondary" type="button" :label="t('payments.order.void')" :disabled="store.pending" :data-test="`void-${payment.id}`" @click="openVoid(payment.id)" />
      </li>
    </ul>
  </AppCard>
</template>

<style scoped>
.order-payments__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-3); }
.order-payments__row, .order-payments__panel { display: flex; flex-direction: column; gap: var(--space-2); }
.order-payments__head { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.order-payments__grid { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); margin: 0 0 var(--space-2); }
.order-payments__grid dd { margin: 0; text-align: right; }
.order-payments__strong { font-weight: 700; }
.order-payments__muted { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.order-payments__buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.order-payments__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.order-payments__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
</style>
