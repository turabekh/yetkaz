<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import BarcodeScanner from '../../base/BarcodeScanner.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import QtyStepper from '../../base/QtyStepper.vue'
import { paymentMethods } from '../../../core/api/sales'
import { lineTotal, parseWeight, qtyText } from '../../../core/domain/quickSell'
import { fromMilli, toMilli } from '../../../core/domain/quantity'
import { translateErrorCode } from '../../../core/i18n/errors'
import { listenForWedge } from '../../../core/scanner/keyboardWedge'
import { stepMilliOf, useQuickSellStore, type CartLine, type SellableProduct } from '../../../core/stores/quickSell'

const { t, locale } = useI18n()
const store = useQuickSellStore()
const cameraOpen = ref(false)
const query = ref('')
let stopWedge: (() => void) | null = null
let searchTimer: ReturnType<typeof setTimeout> | undefined

const errorText = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))

function nameOf(product: SellableProduct): string {
  return locale.value === 'ru' ? product.name_ru : product.name_uz
}
function unitOf(product: SellableProduct): string {
  return t(`quickSell.units.${product.unit}`)
}
function onScan(code: string) {
  void store.scan(code)
}
const codePattern = /^(?=\S*\d)\S{4,}$/

function onSearchEnter() {
  const text = query.value.trim()
  if (!codePattern.test(text)) return
  query.value = ''
  store.clearSearch()
  clearTimeout(searchTimer)
  void store.scan(text)
}
function onReceived(event: Event) {
  const input = event.target as HTMLInputElement
  store.setReceived(input.value)
  input.value = store.receivedText
}
function weightText(line: CartLine): string {
  return line.qtyMilli > 0 ? qtyText(line.qtyMilli) : ''
}
function onSearch(value: string) {
  query.value = String(value ?? '')
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => void store.search(query.value), 250)
}
function pick(product: SellableProduct) {
  store.addProduct(product)
  query.value = ''
  store.clearSearch()
}
function onStep(line: CartLine, value: number) {
  store.setQty(line.product.id, toMilli(value))
}
function onWeight(line: CartLine, event: Event) {
  const milli = parseWeight((event.target as HTMLInputElement).value)
  if (milli !== null) store.setQty(line.product.id, milli)
  ;(event.target as HTMLInputElement).value = weightText(line)
}
function stepOf(line: CartLine): number {
  return fromMilli(stepMilliOf(line.product))
}

onMounted(() => {
  stopWedge = listenForWedge(window, { onScan })
})
watch(
  () => store.focusSeq,
  async () => {
    await nextTick()
    const id = store.focusProductId
    if (id) document.querySelector<HTMLInputElement>(`[data-weight-for="${id}"]`)?.focus()
  }
)
onBeforeUnmount(() => {
  stopWedge?.()
  clearTimeout(searchTimer)
})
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
        <div class="quick-sell__find">
          <label class="quick-sell__weight quick-sell__search">
            <span>{{ t('quickSell.search') }}</span>
            <input :value="query" type="search" autocomplete="off" class="quick-sell__weight-input quick-sell__search-input" data-test="sale-search" @input="onSearch(($event.target as HTMLInputElement).value)" @keydown.enter.prevent="onSearchEnter">
          </label>
          <AppButton
            :label="cameraOpen ? t('quickSell.closeCamera') : t('quickSell.camera')"
            variant="secondary"
            icon="photo_camera"
            data-test="camera-toggle"
            @click="cameraOpen = !cameraOpen"
          />
        </div>
        <BarcodeScanner v-if="cameraOpen" :listen-wedge="false" @scanned="onScan" />

        <p v-if="store.searchState === 'loading'" class="quick-sell__hint">{{ t('quickSell.searching') }}</p>
        <p v-else-if="store.searchState === 'error'" class="quick-sell__error" role="alert">{{ t('quickSell.searchError') }}</p>
        <p v-else-if="store.searchState === 'ready' && !store.searchItems.length" class="quick-sell__hint">{{ t('quickSell.searchEmpty') }}</p>
        <ul v-if="store.searchItems.length" class="quick-sell__results" data-test="search-results">
          <li v-for="product in store.searchItems" :key="product.id">
            <button type="button" class="quick-sell__result" :aria-label="t('quickSell.add', { name: nameOf(product) })" data-test="search-result" @click="pick(product)">
              <span>{{ nameOf(product) }}</span>
              <MoneyText :amount="product.price" size="sm" />
            </button>
          </li>
        </ul>

        <p v-if="store.unknownCode" class="quick-sell__error" role="alert" data-test="unknown-code">{{ t('quickSell.unknown', { code: store.unknownCode }) }}</p>
        <p v-if="errorText" class="quick-sell__error" role="alert" data-test="sale-error">{{ errorText }}</p>
        <p v-if="store.errorCode && store.clientId" class="quick-sell__hint" data-test="sale-retry-hint">{{ t('quickSell.retry') }}</p>

        <EmptyState v-if="!store.lines.length" icon="qr_code_scanner" :text="t('quickSell.empty')" data-test="cart-empty" />
        <ul v-else class="quick-sell__lines" data-test="cart-lines">
          <li v-for="line in store.lines" :key="line.product.id" class="quick-sell__line" data-test="cart-line">
            <div class="quick-sell__line-head">
              <span class="quick-sell__name">{{ nameOf(line.product) }}</span>
              <MoneyText :amount="lineTotal(line.qtyMilli, line.product.price)" data-test="line-total" />
            </div>
            <div class="quick-sell__line-controls">
              <label v-if="line.product.is_weighed" class="quick-sell__weight">
                <span>{{ t('quickSell.weight', { unit: unitOf(line.product) }) }}</span>
                <input
                  type="text"
                  inputmode="decimal"
                  class="quick-sell__weight-input"
                  :value="weightText(line)"
                  :data-weight-for="line.product.id"
                  :placeholder="t('quickSell.weightPlaceholder')"
                  data-test="weight-input"
                  @change="onWeight(line, $event)"
                  @keydown.enter.prevent="onWeight(line, $event)"
                >
              </label>
              <QtyStepper
                v-else
                :model-value="fromMilli(line.qtyMilli)"
                :unit-label="unitOf(line.product)"
                :step="stepOf(line)"
                @update:model-value="onStep(line, $event)"
                @remove="store.remove(line.product.id)"
              />
              <AppButton :label="t('quickSell.remove')" variant="quiet" icon="delete" data-test="line-remove" @click="store.remove(line.product.id)" />
            </div>
          </li>
        </ul>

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
.quick-sell__find { display: flex; gap: var(--space-2); align-items: center; }
.quick-sell__search { flex: 1; }
.quick-sell__search-input { width: 100%; }
.quick-sell__find { align-items: flex-end; }
.quick-sell__hint { color: var(--ink-2); margin: 0; }
.quick-sell__error { color: var(--danger); margin: 0; display: flex; gap: var(--space-2); align-items: center; }
.quick-sell__results, .quick-sell__lines { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.quick-sell__result {
  width: 100%; min-height: var(--touch); display: flex; justify-content: space-between; align-items: center; gap: var(--space-2);
  padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface);
  color: var(--ink); font: inherit; font-size: var(--text-md); text-align: left;
}
.quick-sell__line { padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); display: flex; flex-direction: column; gap: var(--space-2); }
.quick-sell__line-head { display: flex; justify-content: space-between; gap: var(--space-2); }
.quick-sell__name { font-size: var(--text-md); font-weight: 600; }
.quick-sell__line-controls { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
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
</style>
