<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { formatQty } from '../../../core/domain/quantity'
import { isWeighedUnit, returnableMilli } from '../../../core/domain/posReturn'
import { milliToText } from '../../../core/domain/quantity'
import { translateErrorCode } from '../../../core/i18n/errors'
import type { RefundMethod, ReturnableLine } from '../../../core/api/pos'
import { usePosStore } from '../../../core/stores/pos'
import { usePosReturnStore } from '../../../core/stores/posReturn'

const { t, locale } = useI18n()
const pos = usePosStore()
const ret = usePosReturnStore()
const refundMethods: readonly RefundMethod[] = ['cash', 'card']

const lookupText = computed(() => (ret.lookupError ? translateErrorCode(t, ret.lookupError) : ''))
const errorText = computed(() => (ret.errorCode ? translateErrorCode(t, ret.errorCode) : ''))

function nameOf(line: ReturnableLine) {
  return locale.value === 'ru' ? line.name_ru : line.name_uz
}
function qtyOf(qty: string | number, unit: string) {
  return formatQty(qty, t(`units.${unit}`))
}
function availableText(line: ReturnableLine) {
  return qtyOf(milliToText(returnableMilli(line)), line.unit)
}
function onNumber(event: Event) {
  const input = event.target as HTMLInputElement
  ret.setNumberText(input.value)
  input.value = ret.numberText
}
onMounted(() => {
  void pos.loadShift()
})
</script>

<template>
  <q-page class="pos-return">
    <h1 class="pos-return__title">{{ t('posDocs.returnTitle') }}</h1>

    <p v-if="pos.shiftState === 'loading' && !pos.shift" class="pos-return__hint" data-test="return-shift-loading">{{ t('pos.loading') }}</p>
    <div v-else-if="pos.shiftState === 'error'">
      <p class="pos-return__error" role="alert">{{ t('pos.loadError') }}</p>
      <AppButton :label="t('pos.retry')" variant="secondary" icon="refresh" @click="pos.loadShift()" />
    </div>
    <div v-else-if="!pos.shift" data-test="return-needs-shift">
      <p class="pos-return__hint">{{ translateErrorCode(t, 'pos.shift_required') }}</p>
      <router-link :to="{ name: 'staff-pos' }" class="pos-return__link">{{ t('pos.openShift') }}</router-link>
    </div>

    <section v-else-if="ret.done" class="pos-return__done" data-test="return-done">
      <p class="pos-return__strong" data-test="return-done-number">{{ t('posDocs.done', { number: ret.done.number }) }}</p>
      <p class="pos-return__row">
        <span>{{ t('posDocs.refundTotal') }}</span>
        <MoneyText :amount="ret.done.total" size="3xl" data-test="return-done-total" />
      </p>
      <router-link :to="{ name: 'staff-pos-receipt', params: { kind: 'return', id: ret.done.id } }" class="pos-return__link" data-test="return-receipt-link">
        <q-icon name="print" size="24px" />
        <span>{{ t('posDocs.printReturn') }}</span>
      </router-link>
      <AppButton :label="t('posDocs.another')" size="lg" block icon="undo" data-test="return-another" @click="ret.startOver()" />
    </section>

    <template v-else>
      <div class="pos-return__lookup">
        <label class="pos-return__field">
          <span>{{ t('posDocs.saleNumberLabel') }}</span>
          <input
            :value="ret.numberText" type="text" inputmode="numeric" class="pos-return__input" data-test="return-number"
            @input="onNumber" @keydown.enter.prevent="ret.lookup()"
          >
        </label>
        <AppButton type="button" :label="t('posDocs.find')" icon="search" size="lg" :loading="ret.looking" :disabled="!ret.numberText" data-test="return-find" @click="ret.lookup()" />
      </div>
      <p v-if="lookupText" class="pos-return__error" role="alert" data-test="return-lookup-error">{{ lookupText }}</p>

      <template v-if="ret.sale">
        <p class="pos-return__strong" data-test="return-sale">{{ t('posDocs.saleNumber', { number: ret.sale.number }) }}</p>
        <p v-if="ret.sale.status === 'voided'" class="pos-return__error" role="alert" data-test="return-sale-voided">{{ t('posDocs.saleVoided') }}</p>
        <ul class="pos-return__lines">
          <li v-for="line in ret.sale.lines" :key="line.id" class="pos-return__line" data-test="return-line">
            <span class="pos-return__name">{{ nameOf(line) }}</span>
            <span class="pos-return__meta">{{ t('posDocs.sold', { qty: qtyOf(line.qty, line.unit) }) }}</span>
            <span v-if="returnableMilli(line) === 0" class="pos-return__meta" data-test="return-line-full">{{ t('posDocs.nothingLeft') }}</span>
            <template v-else>
              <span class="pos-return__meta" data-test="return-line-available">{{ t('posDocs.available', { qty: availableText(line) }) }}</span>
              <div class="pos-return__qty">
                <AppButton v-if="!isWeighedUnit(line.unit)" type="button" :label="t('posDocs.less')" icon="remove" variant="secondary" data-test="return-less" @click="ret.step(line.id, -1)" />
                <input
                  :value="ret.qtyTexts[line.id] ?? ''" type="text" :inputmode="isWeighedUnit(line.unit) ? 'decimal' : 'numeric'" class="pos-return__input pos-return__qty-input"
                  :aria-label="t('posDocs.qtyLabel', { name: nameOf(line) })" data-test="return-qty"
                  @input="ret.setQtyText(line.id, ($event.target as HTMLInputElement).value)" @keydown.enter.prevent
                >
                <AppButton v-if="!isWeighedUnit(line.unit)" type="button" :label="t('posDocs.more')" icon="add" variant="secondary" data-test="return-more" @click="ret.step(line.id, 1)" />
              </div>
              <span v-if="ret.invalid[line.id]" class="pos-return__error" role="alert" data-test="return-qty-invalid">{{ t('posDocs.qtyInvalid', { qty: availableText(line) }) }}</span>
            </template>
          </li>
        </ul>

        <fieldset class="pos-return__methods">
          <legend>{{ t('posDocs.refundMethod') }}</legend>
          <label v-for="method in refundMethods" :key="method" class="pos-return__method">
            <input v-model="ret.refundMethod" type="radio" name="refund-method" :value="method" :data-test="`refund-${method}`">
            <q-icon :name="method === 'cash' ? 'payments' : 'credit_card'" size="20px" />
            <span>{{ t(method === 'cash' ? 'posDocs.cash' : 'posDocs.card') }}</span>
          </label>
        </fieldset>

        <label class="pos-return__field">
          <span>{{ t('posDocs.reason') }}</span>
          <textarea v-model="ret.reason" maxlength="500" rows="2" class="pos-return__input" data-test="return-reason" />
        </label>

        <p v-if="errorText" class="pos-return__error" role="alert" data-test="return-error">{{ errorText }}</p>
        <p v-if="ret.errorCode && ret.clientId" class="pos-return__hint" data-test="return-retry-hint">{{ t('posDocs.retryHint') }}</p>

        <div class="pos-return__bar">
          <p class="pos-return__row">
            <span>{{ t('posDocs.refundTotal') }}</span>
            <MoneyText :amount="ret.refundTotal" size="xl" data-test="return-preview" />
          </p>
          <AppButton type="button" :label="t('posDocs.submit')" size="lg" block icon="undo" :loading="ret.submitting" :disabled="!ret.canSubmit" data-test="return-submit" @click="ret.submit()" />
        </div>
      </template>
    </template>

    <router-link :to="{ name: 'staff-pos' }" class="pos-return__link no-print" data-test="back-to-till">{{ t('pos.backToTill') }}</router-link>
  </q-page>
</template>

<style scoped>
.pos-return { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.pos-return__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.pos-return__hint { color: var(--ink-2); margin: 0; }
.pos-return__error { color: var(--danger); margin: 0; }
.pos-return__strong { font-weight: 700; font-size: var(--text-lg); margin: 0; }
.pos-return__lookup { display: flex; gap: var(--space-2); align-items: flex-end; }
.pos-return__lookup .pos-return__field { flex: 1; }
.pos-return__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--ink-2); }
.pos-return__input {
  min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-sm);
  font: inherit; font-size: var(--text-lg); color: var(--ink); background: var(--surface);
}
.pos-return__lines { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-3); }
.pos-return__line { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-sm); }
.pos-return__name { font-weight: 600; }
.pos-return__meta { color: var(--ink-2); font-size: var(--text-sm); }
.pos-return__qty { display: flex; gap: var(--space-2); align-items: center; }
.pos-return__qty-input { width: 8rem; text-align: center; }
.pos-return__methods { border: 0; padding: 0; margin: 0; display: flex; gap: var(--space-4); }
.pos-return__method { min-height: var(--touch); display: inline-flex; align-items: center; gap: var(--space-2); }
.pos-return__row { display: flex; justify-content: space-between; align-items: baseline; gap: var(--space-3); margin: 0; }
.pos-return__bar { position: sticky; bottom: 0; background: var(--surface); padding: var(--space-3) 0; display: flex; flex-direction: column; gap: var(--space-2); }
.pos-return__done { display: flex; flex-direction: column; gap: var(--space-3); }
.pos-return__link { min-height: var(--touch); display: inline-flex; align-items: center; gap: var(--space-2); color: var(--primary); font-weight: 600; }
</style>
