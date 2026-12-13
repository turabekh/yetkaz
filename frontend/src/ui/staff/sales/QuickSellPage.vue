<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import SaleCartPanel from './SaleCartPanel.vue'
import { paymentMethods } from '../../../core/api/sales'
import { translateErrorCode } from '../../../core/i18n/errors'
import { listenForWedge } from '../../../core/scanner/keyboardWedge'
import { useQuickSellStore } from '../../../core/stores/quickSell'

const { t } = useI18n()
const store = useQuickSellStore()

const errorText = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))

function onReceived(event: Event) {
  const input = event.target as HTMLInputElement
  store.setReceived(input.value)
  input.value = store.receivedText
}
let stopWedge: (() => void) | null = null
onMounted(() => {
  stopWedge = listenForWedge(window, { onScan: (code) => void store.scan(code) })
})
onBeforeUnmount(() => stopWedge?.())
</script>
<template>
  <q-page class="quick-sell">
    <section v-if="store.completed" class="quick-sell__done" data-test="sale-done">
      <q-icon :name="store.completed.status === 'voided' ? 'block' : 'check_circle'" size="64px" class="quick-sell__done-icon" />
      <h1 class="quick-sell__title" data-test="sale-done-number">{{ t(store.completed.status === 'voided' ? 'quickSell.doneVoided' : 'quickSell.done', { number: store.completed.number }) }}</h1>
      <p v-if="store.replayNotice" class="quick-sell__hint" role="status" data-test="sale-replay">{{ t('quickSell.replayed') }}</p>
      <MoneyText :amount="store.completed.total" size="3xl" data-test="sale-done-total" />
      <AppButton :label="t('quickSell.newSale')" size="lg" block icon="add_shopping_cart" data-test="new-sale" @click="store.newSale()" />
    </section>

    <template v-else>
      <div class="quick-sell__body">
        <h1 class="quick-sell__title">{{ t('quickSell.title') }}</h1>
        <SaleCartPanel :store="store">
          <template #messages>
            <p v-if="errorText" class="quick-sell__error" role="alert" data-test="sale-error">{{ errorText }}</p>
            <p v-if="store.errorCode && store.clientId" class="quick-sell__hint" data-test="sale-retry-hint">{{ t('quickSell.retry') }}</p>
          </template>
        </SaleCartPanel>

        <fieldset class="quick-sell__payment">
          <legend>{{ t('quickSell.payment') }}</legend>
          <label v-for="method in paymentMethods" :key="method" class="quick-sell__method" :class="{ 'quick-sell__method--on': store.payment === method }">
            <input v-model="store.payment" type="radio" name="payment" :value="method" :data-test="`pay-${method}`">
            <q-icon :name="method === 'cash' ? 'payments' : 'credit_card'" size="20px" />
            <span>{{ t(`quickSell.${method}`) }}</span>
          </label>
        </fieldset>
        <div v-if="store.payment === 'cash'" class="quick-sell__cash">
          <label class="quick-sell__weight">
            <span>{{ t('quickSell.received') }}</span>
            <input :value="store.receivedText" type="text" inputmode="numeric" maxlength="10" class="quick-sell__weight-input" data-test="received-input" @input="onReceived" @keydown.enter.prevent="($event.target as HTMLInputElement).blur()">
          </label>
          <p v-if="store.change !== null && store.change >= 0" class="quick-sell__change" data-test="change">
            <span>{{ t('quickSell.change') }}</span>
            <MoneyText :amount="store.change" size="lg" />
          </p>
          <p v-else-if="store.change !== null" class="quick-sell__error" data-test="short">
            <span>{{ t('quickSell.short') }}</span>
            <MoneyText :amount="-store.change" size="lg" />
          </p>
        </div>
      </div>

      <footer class="quick-sell__bar">
        <p v-if="store.needsWeight" class="quick-sell__hint" data-test="needs-weight">{{ t('quickSell.needsWeight') }}</p>
        <div class="quick-sell__total">
          <span>{{ t('quickSell.total') }}</span>
          <MoneyText :amount="store.total" size="xl" data-test="sale-total" />
        </div>
        <AppButton
          :label="t('quickSell.complete')"
          size="lg"
          block
          icon="check"
          :loading="store.submitting"
          :disabled="!store.canComplete"
          data-test="complete-sale"
          @click="store.complete()"
        />
      </footer>
    </template>
  </q-page>
</template>

<style scoped>
.quick-sell { display: flex; flex-direction: column; min-height: 100%; }
.quick-sell__body { flex: 1; padding: var(--space-4); padding-bottom: var(--space-10); display: flex; flex-direction: column; gap: var(--space-3); }
.quick-sell__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.quick-sell__hint { color: var(--ink-2); margin: 0; }
.quick-sell__error { color: var(--danger); margin: 0; display: flex; gap: var(--space-2); align-items: center; }
.quick-sell__weight { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--ink-2); }
.quick-sell__weight-input {
  min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-sm);
  font: inherit; font-size: var(--text-lg); color: var(--ink); background: var(--surface); width: 10rem;
}
.quick-sell__payment { border: 0; margin: 0; padding: 0; display: flex; gap: var(--space-2); flex-wrap: wrap; }
.quick-sell__payment legend { font-size: var(--text-sm); color: var(--ink-2); margin-bottom: var(--space-1); }
.quick-sell__method {
  flex: 1; min-height: var(--touch); display: flex; align-items: center; justify-content: center; gap: var(--space-2);
  border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); font-size: var(--text-md); font-weight: 600;
}
.quick-sell__method--on { border-color: var(--primary); background: var(--primary-tint); }
.quick-sell__cash { display: flex; align-items: flex-end; gap: var(--space-4); flex-wrap: wrap; }
.quick-sell__change { margin: 0; display: flex; flex-direction: column; }
.quick-sell__bar {
  position: sticky; bottom: 0; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3) var(--space-4);
  background: var(--surface); border-top: 1px solid var(--line); box-shadow: var(--shadow-2);
}
.quick-sell__total { display: flex; justify-content: space-between; align-items: baseline; font-size: var(--text-lg); }
.quick-sell__done { padding: var(--space-6) var(--space-4); display: flex; flex-direction: column; align-items: center; gap: var(--space-4); text-align: center; }
.quick-sell__done-icon { color: var(--primary); }
@media (max-width: 599px) {
  .quick-sell__body { padding: var(--space-3) var(--space-4) var(--space-8); }
  .quick-sell__title { font-size: var(--text-xl); }
  .quick-sell__cash .quick-sell__weight { flex: 1 1 140px; min-width: 0; }
  .quick-sell__cash .quick-sell__weight-input { width: 100%; box-sizing: border-box; }
}
</style>
