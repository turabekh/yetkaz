<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import type { PickLine } from '../../../core/api/picking'
import type { StaffProduct } from '../../../core/api/sales'
import { notFoundOptions } from '../../../core/domain/substitution'
import { milliToText, toMilli } from '../../../core/domain/quantity'
import { useSubstituteSearchStore } from '../../../core/stores/substituteSearch'
import AppButton from '../../base/AppButton.vue'
import QtyStepper from '../../base/QtyStepper.vue'
import WeighPad from './WeighPad.vue'

const props = defineProps<{ line: PickLine; name: string; policy: string | null; excludeIds: string[] }>()
const emit = defineEmits<{ out: []; substitute: [productId: string, qty: string]; cancel: [] }>()
const { t, locale } = useI18n()
const search = useSubstituteSearchStore()
const step = ref<'choose' | 'search' | 'qty'>('choose')
const chosen = ref<StaffProduct | null>(null)
const qty = ref(1)
const options = computed(() => notFoundOptions(props.policy))

function nameOf(product: StaffProduct) {
  return locale.value === 'ru' ? product.name_ru : product.name_uz
}
function startSearch() {
  search.reset()
  step.value = 'search'
}
function choose(product: StaffProduct) {
  chosen.value = product
  qty.value = Number(product.step) || 1
  step.value = 'qty'
}
function submit(value: string) {
  if (chosen.value) emit('substitute', chosen.value.id, value)
}
const weighLine = computed<PickLine | null>(() =>
  chosen.value
    ? { ...props.line, product_id: chosen.value.id, name_uz: chosen.value.name_uz, name_ru: chosen.value.name_ru, unit: chosen.value.unit, step: chosen.value.step, is_weighed: true, unit_price: chosen.value.price }
    : null
)
</script>

<template>
  <div class="sheet" role="dialog" :aria-label="t('picking.sub.sheetTitle', { name })" data-test="sub-sheet">
    <h2 class="sheet__title">{{ t('picking.sub.sheetTitle', { name }) }}</h2>
    <template v-if="step === 'choose'">
      <AppButton v-if="options.includes('out')" size="lg" block variant="secondary" :label="t('picking.sub.markOut')" data-test="sub-out" @click="emit('out')" />
      <AppButton v-if="options.includes('substitute')" size="lg" block :label="t('picking.sub.offer')" data-test="sub-offer" @click="startSearch" />
      <AppButton variant="secondary" block :label="t('picking.sub.cancel')" data-test="sub-cancel" @click="emit('cancel')" />
    </template>
    <template v-else-if="step === 'search'">
      <input
        class="sheet__search"
        type="search"
        :placeholder="t('picking.sub.search')"
        :aria-label="t('picking.sub.search')"
        :value="search.query"
        data-test="sub-search"
        @input="search.search(($event.target as HTMLInputElement).value, excludeIds)"
        @keydown.enter.prevent
      >
      <p v-if="search.state === 'loading'" data-test="sub-searching">{{ t('picking.sub.searching') }}</p>
      <p v-else-if="search.state === 'error'" role="alert" data-test="sub-search-error">{{ t('picking.sub.searchError') }}</p>
      <p v-else-if="search.state === 'ready' && search.items.length === 0" data-test="sub-search-empty">{{ t('picking.sub.searchEmpty') }}</p>
      <button v-for="product in search.items" :key="product.id" type="button" class="sheet__result" data-test="sub-result" @click="choose(product)">{{ nameOf(product) }}</button>
      <AppButton variant="secondary" block :label="t('picking.sub.back')" data-test="sub-back" @click="step = 'choose'" />
    </template>
    <template v-else-if="chosen && !chosen.is_weighed">
      <span class="sheet__chosen" data-test="sub-chosen">{{ nameOf(chosen) }}</span>
      <QtyStepper v-model="qty" :step="Number(chosen.step) || 1" :min="Number(chosen.step) || 1" :unit-label="t(`cart.units.${chosen.unit}`)" :group-label="t('picking.sub.qty')" data-test="sub-qty" />
      <AppButton size="lg" block :label="t('picking.sub.submit')" data-test="sub-submit" @click="submit(milliToText(toMilli(qty)))" />
      <AppButton variant="secondary" block :label="t('picking.sub.back')" @click="step = 'search'" />
    </template>
  </div>
  <WeighPad v-if="step === 'qty' && chosen && chosen.is_weighed && weighLine" :line="weighLine" :name="nameOf(chosen)" :overweight-pct="null" @submit="submit" @cancel="step = 'search'" />
</template>

<style scoped>
.sheet { position: fixed; left: 0; right: 0; bottom: 0; z-index: 10; display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4) var(--space-4) calc(var(--space-5) + env(safe-area-inset-bottom)); background: var(--surface); border-top: 1px solid var(--line); border-radius: var(--radius-lg) var(--radius-lg) 0 0; }
.sheet__title { margin: 0; font-size: var(--text-lg); font-weight: 700; }
.sheet__search { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); font: inherit; }
.sheet__result { min-height: var(--touch); text-align: left; padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); font: inherit; font-weight: 600; }
.sheet__chosen { font-size: var(--text-lg); font-weight: 700; }
</style>
