<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import SaleCartPanel from '../sales/SaleCartPanel.vue'
import { posPaymentModes } from '../../../core/domain/pos'
import { translateErrorCode } from '../../../core/i18n/errors'
import { listenForWedge } from '../../../core/scanner/keyboardWedge'
import { usePosStore } from '../../../core/stores/pos'
import { usePosCartStore } from '../../../core/stores/quickSell'

const { t } = useI18n()
const pos = usePosStore()
const cart = usePosCartStore()
const errorText = computed(() => (pos.errorCode ? translateErrorCode(t, pos.errorCode) : ''))
const modeIcons = { cash: 'payments', card: 'credit_card', split: 'call_split' } as const

function digits(event: Event, apply: (text: string) => void, current: () => string) {
  const input = event.target as HTMLInputElement
  apply(input.value)
  input.value = current()
}
function splitText(value: number | null): string {
  return value === null ? '' : String(value)
}
function onSplit(side: 'cash' | 'card', event: Event) {
  digits(event, (text) => pos.setSplit(side, text), () => splitText(pos.splitAmounts[side]))
}
function onScan(code: string) {
  if (!pos.shift) return
  if (pos.completed) pos.newSale()
  void cart.scan(code)
}
let stopWedge: (() => void) | null = null
onMounted(() => {
  stopWedge = listenForWedge(window, { onScan })
  void pos.loadShift()
})
onBeforeUnmount(() => stopWedge?.())
</script>

<template>
  <q-page class="pos">
    <p v-if="pos.shiftState === 'loading' && !pos.shift" class="pos__body pos__hint" data-test="pos-loading">{{ t('pos.loading') }}</p>
    <div v-else-if="pos.shiftState === 'error'" class="pos__body">
      <p class="pos__error" role="alert" data-test="pos-load-error">{{ t('pos.loadError') }}</p>
      <AppButton :label="t('pos.retry')" variant="secondary" icon="refresh" @click="pos.loadShift()" />
    </div>

    <form v-else-if="pos.shiftState === 'ready' && !pos.shift" class="pos__body" data-test="open-shift" @submit.prevent="pos.openShift()">
      <h1 class="pos__title">{{ t('pos.openTitle') }}</h1>
      <label class="pos__field">
        <span>{{ t('pos.openingCash') }}</span>
        <input :value="pos.openingText" type="text" inputmode="numeric" class="pos__input" data-test="opening-cash" @input="digits($event, pos.setOpeningText, () => pos.openingText)">
      </label>
      <p v-if="errorText" class="pos__error" role="alert" data-test="pos-error">{{ errorText }}</p>
      <AppButton type="submit" :label="t('pos.openShift')" size="lg" block icon="lock_open" :loading="pos.opening" :disabled="!pos.openingText" data-test="open-shift-submit" />
    </form>

    <section v-else-if="pos.completed" class="pos__done" data-test="pos-done">
      <q-icon name="check_circle" size="64px" class="pos__done-icon" />
      <h1 class="pos__title" data-test="pos-done-number">{{ t('pos.done', { number: pos.completed.number }) }}</h1>
      <p v-if="pos.replayed" class="pos__hint" role="status" data-test="pos-replay">{{ t('quickSell.replayed') }}</p>
      <MoneyText :amount="pos.completed.total" size="3xl" data-test="pos-done-total" />
      <p v-if="pos.completed.change !== null" class="pos__change" data-test="pos-done-change">
        <span>{{ t('pos.change') }}</span>
        <MoneyText :amount="pos.completed.change" size="xl" />
      </p>
      <router-link :to="{ name: 'staff-pos-receipt', params: { kind: 'sale', id: pos.completed.id } }" class="pos__link" data-test="print-receipt">
        <q-icon name="print" size="24px" />
        <span>{{ t('pos.printReceipt') }}</span>
      </router-link>
      <AppButton :label="t('quickSell.newSale')" size="lg" block icon="add_shopping_cart" data-test="pos-new-sale" @click="pos.newSale()" />
    </section>

    <template v-else-if="pos.shift">
      <div class="pos__body">
        <div class="pos__head">
          <h1 class="pos__title">{{ t('pos.title') }}</h1>
          <router-link :to="{ name: 'staff-pos-shift' }" class="pos__link" data-test="close-shift-link">
            <q-icon name="lock" size="20px" />
            <span>{{ t('pos.closeShiftLink') }}</span>
          </router-link>
          <router-link :to="{ name: 'staff-pos-return' }" class="pos__link" data-test="return-link">
            <q-icon name="undo" size="20px" />
            <span>{{ t('posDocs.returnLink') }}</span>
          </router-link>
          <router-link :to="{ name: 'staff-pos-shifts' }" class="pos__link" data-test="shifts-link">
            <q-icon name="summarize" size="20px" />
            <span>{{ t('posDocs.shiftsLink') }}</span>
          </router-link>
        </div>
        <SaleCartPanel :store="cart">
          <template #messages>
            <p v-if="cart.errorCode" class="pos__error" role="alert" data-test="scan-error">{{ translateErrorCode(t, cart.errorCode) }}</p>
            <p v-if="errorText" class="pos__error" role="alert" data-test="pos-error">{{ errorText }}</p>
            <p v-if="pos.errorCode && pos.clientId" class="pos__hint" data-test="pos-retry-hint">{{ t('quickSell.retry') }}</p>
          </template>
        </SaleCartPanel>

        <fieldset class="pos__payment">
          <legend>{{ t('pos.pay') }}</legend>
          <label v-for="mode in posPaymentModes" :key="mode" class="pos__method" :class="{ 'pos__method--on': pos.mode === mode }">
            <input :checked="pos.mode === mode" type="radio" name="pos-payment" :value="mode" :data-test="`pos-pay-${mode}`" @change="pos.setMode(mode)">
            <q-icon :name="modeIcons[mode]" size="20px" />
            <span>{{ t(mode === 'split' ? 'pos.split' : `quickSell.${mode}`) }}</span>
          </label>
        </fieldset>
        <div v-if="pos.mode === 'split'" class="pos__row">
          <label class="pos__field">
            <span>{{ t('pos.cashPart') }}</span>
            <input :value="splitText(pos.splitAmounts.cash)" type="text" inputmode="numeric" class="pos__input" data-test="split-cash" @input="onSplit('cash', $event)">
          </label>
          <label class="pos__field">
            <span>{{ t('pos.cardPart') }}</span>
            <input :value="splitText(pos.splitAmounts.card)" type="text" inputmode="numeric" class="pos__input" data-test="split-card" @input="onSplit('card', $event)">
          </label>
        </div>
        <p v-if="pos.splitMismatch" class="pos__error" role="alert" data-test="split-mismatch">{{ t('pos.splitMismatch') }}</p>
        <div v-if="pos.cashPart > 0" class="pos__row">
          <label class="pos__field">
            <span>{{ t('pos.tendered') }}</span>
            <input :value="pos.tenderedText" type="text" inputmode="numeric" class="pos__input" data-test="tendered" @input="digits($event, pos.setTendered, () => pos.tenderedText)" @keydown.enter.prevent="($event.target as HTMLInputElement).blur()">
          </label>
          <p v-if="pos.change !== null && pos.change >= 0" class="pos__change" data-test="pos-change">
            <span>{{ t('pos.change') }}</span>
            <MoneyText :amount="pos.change" size="lg" />
          </p>
          <p v-else-if="pos.change !== null" class="pos__error" data-test="pos-short">
            <span>{{ t('quickSell.short') }}</span>
            <MoneyText :amount="-pos.change" size="lg" />
          </p>
        </div>
      </div>

      <footer class="pos__bar">
        <p v-if="cart.needsWeight" class="pos__hint">{{ t('quickSell.needsWeight') }}</p>
        <div class="pos__total">
          <span>{{ t('quickSell.total') }}</span>
          <MoneyText :amount="pos.total" size="xl" data-test="pos-total" />
        </div>
        <AppButton
          :label="t('quickSell.complete')"
          size="lg"
          block
          icon="check"
          :loading="pos.submitting"
          :disabled="!pos.canPay"
          data-test="pos-complete"
          @click="pos.complete()"
        />
      </footer>
    </template>
  </q-page>
</template>

<style scoped>
.pos { display: flex; flex-direction: column; min-height: 100%; }
.pos__body { flex: 1; padding: var(--space-4); padding-bottom: var(--space-10); display: flex; flex-direction: column; gap: var(--space-3); }
.pos__head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: var(--space-2); }
.pos__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.pos__hint { color: var(--ink-2); margin: 0; }
.pos__error { color: var(--danger); margin: 0; display: flex; gap: var(--space-2); align-items: center; }
.pos__link { min-height: var(--touch); display: inline-flex; align-items: center; gap: var(--space-2); color: var(--primary); font-weight: 600; }
.pos__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--ink-2); }
.pos__input {
  min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-sm);
  font: inherit; font-size: var(--text-lg); color: var(--ink); background: var(--surface); width: 10rem;
}
.pos__row { display: flex; align-items: flex-end; gap: var(--space-4); flex-wrap: wrap; }
.pos__payment { border: 0; margin: 0; padding: 0; display: flex; gap: var(--space-2); flex-wrap: wrap; }
.pos__payment legend { font-size: var(--text-sm); color: var(--ink-2); margin-bottom: var(--space-1); }
.pos__method {
  flex: 1; min-height: var(--touch); display: flex; align-items: center; justify-content: center; gap: var(--space-2);
  border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); font-size: var(--text-md); font-weight: 600;
}
.pos__method--on { border-color: var(--primary); background: var(--primary-tint); }
.pos__change { margin: 0; display: flex; flex-direction: column; }
.pos__bar {
  position: sticky; bottom: 0; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3) var(--space-4);
  background: var(--surface); border-top: 1px solid var(--line); box-shadow: var(--shadow-2);
}
.pos__total { display: flex; justify-content: space-between; align-items: baseline; font-size: var(--text-lg); }
.pos__done { padding: var(--space-6) var(--space-4); display: flex; flex-direction: column; align-items: center; gap: var(--space-4); text-align: center; }
.pos__done-icon { color: var(--primary); }
@media (max-width: 599px) {
  .pos__field .pos__input { width: 100%; box-sizing: border-box; }
  .pos__body { padding: var(--space-3) var(--space-4) var(--space-8); }
  .pos__head { gap: 0 var(--space-3); justify-content: flex-start; }
  .pos__head .pos__title { flex-basis: 100%; font-size: var(--text-xl); }
  .pos__head .pos__link { min-height: 36px; gap: var(--space-1); font-size: var(--text-sm); white-space: nowrap; }
  .pos__payment { flex-wrap: nowrap; }
  .pos__method { position: relative; min-width: 0; gap: var(--space-1); font-size: var(--text-sm); white-space: nowrap; }
  .pos__method input { position: absolute; opacity: 0; width: 1px; height: 1px; }
  .pos__method:focus-within { outline: 2px solid var(--primary); outline-offset: 2px; }
  .pos__row { gap: var(--space-2) var(--space-4); }
  .pos__row .pos__field { flex: 1; min-width: 0; }
}
</style>
