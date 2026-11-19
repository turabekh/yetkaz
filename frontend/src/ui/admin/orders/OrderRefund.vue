<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { parseRefundAmount, refundNoteMax } from '../../../core/domain/orderCancel'
import { formatMoney } from '../../../core/domain/money'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'
import AppButton from '../../base/AppButton.vue'

const { t } = useI18n()
const store = useAdminOrderStore()
const due = computed(() => store.order?.refund_due ?? 0)
const amount = ref('')
const method = ref<'cash' | 'transfer'>('cash')
const note = ref('')
const amountOk = computed(() => parseRefundAmount(amount.value, due.value) !== null)

watch(due, (value) => {
  amount.value = value > 0 ? String(value) : ''
  note.value = ''
}, { immediate: true })

async function submit() {
  if (!amountOk.value || store.pending) return
  await store.refund(amount.value, method.value, note.value)
}
</script>

<template>
  <div v-if="due > 0" class="order-refund" role="status" data-test="order-refund-due">
    <div class="order-refund__head">
      <q-icon name="o_payments" size="24px" />
      <div class="order-refund__text">
        <strong class="order-refund__amount" data-test="order-refund-text">{{ t('adminOrders.cancelInfo.refundDue', { amount: formatMoney(due, t('money.unit')) }) }}</strong>
        <span>{{ t('adminOrders.cancelInfo.refundHint') }}</span>
      </div>
    </div>
    <div class="order-refund__form" data-test="refund-form" @keydown.enter.prevent="submit()">
      <label class="order-refund__field">
        <span>{{ t('adminOrders.refund.amount', { max: formatMoney(due, t('money.unit')) }) }}</span>
        <input v-model="amount" inputmode="numeric" :aria-invalid="!amountOk" data-test="refund-amount">
        <small v-if="!amountOk" class="order-refund__error" data-test="refund-amount-error">{{ t('errors.payment.refund_amount_invalid') }}</small>
      </label>
      <fieldset class="order-refund__methods">
        <legend>{{ t('adminOrders.refund.method') }}</legend>
        <label><input v-model="method" type="radio" value="cash" data-test="refund-cash"> {{ t('payments.method.cash') }}</label>
        <label><input v-model="method" type="radio" value="transfer" data-test="refund-transfer"> {{ t('payments.method.transfer') }}</label>
      </fieldset>
      <label class="order-refund__field">
        <span>{{ t('adminOrders.refund.note') }}</span>
        <textarea v-model="note" rows="2" :maxlength="refundNoteMax" data-test="refund-note" />
      </label>
      <AppButton type="button" variant="danger" :label="t('adminOrders.refund.submit')" :disabled="!amountOk || store.pending" :loading="store.pendingAction === 'refund'" data-test="refund-submit" @click="submit()" />
    </div>
  </div>
</template>

<style scoped>
.order-refund { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); background: var(--danger-tint); border: 1px solid var(--danger); border-radius: var(--radius-lg); }
.order-refund__head { display: flex; align-items: flex-start; gap: var(--space-3); color: var(--danger); }
.order-refund__text { display: flex; flex-direction: column; gap: var(--space-1); color: var(--ink); }
.order-refund__amount { font-size: var(--text-lg); }
.order-refund__form { display: flex; flex-direction: column; gap: var(--space-3); }
.order-refund__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.order-refund__field input, .order-refund__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
.order-refund__methods { display: flex; gap: var(--space-4); margin: 0; padding: 0; border: 0; font-size: var(--text-sm); }
.order-refund__methods label { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); }
.order-refund__error { color: var(--danger); font-weight: 400; }
</style>
