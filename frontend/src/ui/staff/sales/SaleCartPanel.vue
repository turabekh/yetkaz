<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import BarcodeScanner from '../../base/BarcodeScanner.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import QtyStepper from '../../base/QtyStepper.vue'
import { lineTotal, parseWeight, qtyText } from '../../../core/domain/quickSell'
import { fromMilli, toMilli } from '../../../core/domain/quantity'
import { stepMilliOf, type CartLine, type SaleCartStore, type SellableProduct } from '../../../core/stores/quickSell'

const props = defineProps<{ store: SaleCartStore }>()
const { t, locale } = useI18n()
const cameraOpen = ref(false)
const query = ref('')
let searchTimer: ReturnType<typeof setTimeout> | undefined

function nameOf(product: SellableProduct): string {
  return locale.value === 'ru' ? product.name_ru : product.name_uz
}
function unitOf(product: SellableProduct): string {
  return t(`quickSell.units.${product.unit}`)
}
function onScan(code: string) {
  void props.store.scan(code)
}
const codePattern = /^(?=\S*\d)\S{4,}$/

function onSearchEnter() {
  const text = query.value.trim()
  if (!codePattern.test(text)) return
  query.value = ''
  props.store.clearSearch()
  clearTimeout(searchTimer)
  void props.store.scan(text)
}
function weightText(line: CartLine): string {
  return line.qtyMilli > 0 ? qtyText(line.qtyMilli) : ''
}
function onSearch(value: string) {
  query.value = String(value ?? '')
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => void props.store.search(query.value), 250)
}
function pick(product: SellableProduct) {
  props.store.addProduct(product)
  query.value = ''
  props.store.clearSearch()
}
function onStep(line: CartLine, value: number) {
  props.store.setQty(line.product.id, toMilli(value))
}
function onWeight(line: CartLine, event: Event) {
  const milli = parseWeight((event.target as HTMLInputElement).value)
  if (milli !== null) props.store.setQty(line.product.id, milli)
  ;(event.target as HTMLInputElement).value = weightText(line)
}
function stepOf(line: CartLine): number {
  return fromMilli(stepMilliOf(line.product))
}

watch(
  () => props.store.focusSeq,
  async () => {
    await nextTick()
    const id = props.store.focusProductId
    if (id) document.querySelector<HTMLInputElement>(`[data-weight-for="${id}"]`)?.focus()
  }
)
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
})
</script>

<template>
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
  <slot name="messages" />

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
</template>

<style scoped>
.quick-sell__find { display: flex; gap: var(--space-2); align-items: flex-end; }
.quick-sell__search { flex: 1; }
.quick-sell__search-input { width: 100%; }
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
@media (max-width: 599px) {
  .quick-sell__search { min-width: 0; display: flex; flex-direction: column; }
  .quick-sell__find input { width: 100%; min-width: 0; box-sizing: border-box; }
  .quick-sell__line { padding: var(--space-2) var(--space-3); gap: var(--space-1); }
  .quick-sell__line-controls { flex-wrap: nowrap; align-items: flex-end; }
  .quick-sell__line-controls :deep(.app-button--quiet) { flex: none; padding: 0 var(--space-2); color: var(--ink-2); }
  .quick-sell__line-controls :deep(.app-button--quiet .app-button__content > span) { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .quick-sell__weight-input { width: 8rem; }
}
</style>
