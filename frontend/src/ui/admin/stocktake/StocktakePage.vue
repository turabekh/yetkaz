<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { formatQty } from '../../../core/domain/quantity'
import type { LineFilter } from '../../../core/domain/stocktake'
import type { StocktakeLine } from '../../../core/api/stocktakes'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useStocktakeStore } from '../../../core/stores/stocktake'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import BarcodeScanner from '../../base/BarcodeScanner.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import StocktakeStatusPill from './StocktakeStatusPill.vue'

const { t } = useI18n()
const route = useRoute()
const store = useStocktakeStore()
const tab = ref<'count' | 'review'>('count')
const confirming = ref<'post' | 'cancel' | null>(null)
const weight = ref('')
const cancelledNow = ref(false)
const filters: { value: LineFilter; key: string }[] = [
  { value: 'uncounted', key: 'stocktakeCount.filterUncounted' },
  { value: 'all', key: 'stocktakeCount.filterAll' },
  { value: 'difference', key: 'stocktakeCount.filterDifference' }
]

const review = computed(() => store.review)
const errorText = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))
const lastScanned = computed(() => store.lines.find((line) => line.product_id === store.lastScannedId) ?? null)
const isPosted = computed(() => store.review?.stocktake.status === 'posted')

function isNegative(line: StocktakeLine): boolean {
  return store.negativeIds.includes(line.product_id)
}

function qty(line: StocktakeLine, value: string): string {
  return formatQty(value, t(`units.${line.unit}`))
}

function onCounted(line: StocktakeLine, event: Event) {
  const input = event.target as HTMLInputElement
  const value = input.value.trim()
  if (!value) {
    input.value = line.counted ?? ''
    return
  }
  void store.setCounted(line.product_id, value).then((ok) => {
    if (!ok) input.value = line.counted ?? ''
  })
}

async function addWeight() {
  if (await store.addWeight(weight.value)) weight.value = ''
}

async function confirmPost() {
  await store.post()
  confirming.value = null
}

async function confirmCancel() {
  if (await store.cancel()) cancelledNow.value = true
  confirming.value = null
}

function load() {
  confirming.value = null
  cancelledNow.value = false
  void store.load(String(route.params.id))
}

watch(() => route.params.id, (id) => {
  if (id) load()
})

onMounted(load)

onBeforeUnmount(() => store.$reset())
</script>

<template>
  <q-page class="count-page">
    <p v-if="store.state === 'loading' && !review" class="count-page__muted" data-test="count-loading">
      <q-spinner size="20px" />
      <span>{{ t('stocktakeCount.loading') }}</span>
    </p>
    <p v-else-if="store.state === 'error'" class="count-page__error" role="alert" data-test="count-load-error">
      <span>{{ t('stocktakeCount.loadError') }}</span>
      <span>{{ errorText }}</span>
    </p>
    <template v-else-if="review">
      <AdminPageHeader :title="t('stocktakeCount.title', { number: review.stocktake.number })" />
      <StocktakeStatusPill :status="review.stocktake.status" />
      <p class="count-page__progress" data-test="count-progress">{{ t('stocktakeCount.progress', { counted: store.summary.counted_lines, total: store.summary.total_lines }) }}</p>
      <p v-if="!store.isCounting" class="count-page__muted" data-test="count-readonly">
        <q-icon name="o_lock" size="20px" />
        <span>{{ t('stocktakeCount.readOnly') }}</span>
      </p>
      <p v-if="store.posted" class="count-page__ok" role="status" data-test="count-posted">{{ t('stocktakeCount.posted') }}</p>
      <p v-if="cancelledNow" class="count-page__ok" role="status" data-test="count-cancelled">{{ t('stocktakeCount.cancelled') }}</p>

      <div class="count-page__tabs" role="tablist">
        <AppButton :variant="tab === 'count' ? 'primary' : 'secondary'" :label="t('stocktakeCount.tabCount')" role="tab" :aria-selected="tab === 'count'" data-test="count-tab-count" @click="tab = 'count'" />
        <AppButton :variant="tab === 'review' ? 'primary' : 'secondary'" :label="t('stocktakeCount.tabReview')" role="tab" :aria-selected="tab === 'review'" data-test="count-tab-review" @click="tab = 'review'" />
      </div>

      <p v-if="errorText" class="count-page__error" role="alert" data-test="count-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ errorText }}</span>
      </p>

      <template v-if="tab === 'count'">
        <section v-if="store.isCounting" class="count-page__scan" data-test="count-scan">
          <h2 class="count-page__h">{{ t('stocktakeCount.scan') }}</h2>
          <BarcodeScanner @scanned="store.scan($event)" />
          <p v-if="store.unknownCode" class="count-page__error" role="alert" data-test="count-unknown">
            <q-icon name="o_help_outline" size="20px" />
            <span>{{ t('stocktakeCount.unknown', { code: store.unknownCode }) }}</span>
          </p>
          <p v-if="lastScanned" class="count-page__muted" data-test="count-last">{{ t('stocktakeCount.lastScanned', { name: lastScanned.name_uz }) }}</p>
          <div v-if="store.weighLine" class="count-page__weigh" role="dialog" data-test="count-weigh">
            <strong>{{ t('stocktakeCount.weighTitle', { name: store.weighLine.name_uz }) }}</strong>
            <label class="count-page__field">
              <span>{{ t('stocktakeCount.weight') }}</span>
              <input v-model="weight" type="text" inputmode="decimal" autocomplete="off" data-test="count-weigh-input" @keydown.enter.prevent="addWeight">
            </label>
            <AppButton variant="secondary" :label="t('stocktakeCount.weighClose')" data-test="count-weigh-close" @click="void store.closeWeigh()" />
            <AppButton :label="t('stocktakeCount.weighAdd')" :loading="store.busy" :disabled="store.busy || !weight.trim()" data-test="count-weigh-add" @click="addWeight" />
          </div>
        </section>

        <label class="count-page__field">
          <span>{{ t('stocktakeCount.search') }}</span>
          <input v-model="store.query" type="search" autocomplete="off" data-test="count-search" @keydown.enter.prevent>
        </label>
        <div class="count-page__filters">
          <AppButton v-for="item in filters" :key="item.value" :variant="store.filter === item.value ? 'primary' : 'secondary'" :label="t(item.key)" :aria-pressed="store.filter === item.value" :data-test="`count-filter-${item.value}`" @click="store.filter = item.value" />
        </div>

        <EmptyState v-if="store.visibleLines.length === 0" :text="t('stocktakeCount.noLines')" data-test="count-no-lines" />
        <ul v-else class="count-page__lines">
          <li v-for="line in store.visibleLines" :key="line.product_id" class="count-page__line" data-test="count-line">
            <strong data-test="count-line-name">{{ line.name_uz }}</strong>
            <span class="count-page__muted">
              <q-icon :name="line.counted === null ? 'o_radio_button_unchecked' : 'o_check_circle'" size="20px" />
              <span data-test="count-line-state">{{ line.counted === null ? t('stocktakeCount.notCounted') : t('stocktakeCount.counted') }}</span>
            </span>
            <label class="count-page__field">
              <span>{{ t('stocktakeCount.counted') }}</span>
              <input :value="line.counted ?? ''" type="text" inputmode="decimal" autocomplete="off" :disabled="!store.isCounting || store.busy" data-test="count-line-input" @change="onCounted(line, $event)" @keydown.enter.prevent>
            </label>
          </li>
        </ul>
      </template>

      <section v-else class="count-page__review" data-test="count-review">
        <ul class="count-page__lines">
          <li v-for="line in store.lines" :key="line.product_id" :class="['count-page__line', { 'count-page__line--negative': isNegative(line) }]" data-test="review-line">
            <strong>{{ line.name_uz }}</strong>
            <p v-if="isNegative(line)" class="count-page__error" role="alert" data-test="review-negative">
              <q-icon name="o_warning" size="20px" />
              <span>{{ t('stocktakeCount.negativeLine') }}</span>
            </p>
            <dl class="count-page__grid">
              <dt>{{ t('stocktakeCount.expected') }}</dt><dd data-test="review-expected">{{ qty(line, line.expected) }}</dd>
              <dt>{{ t('stocktakeCount.sinceStart') }}</dt><dd data-test="review-since">{{ qty(line, line.since_start) }}</dd>
              <dt>{{ t('stocktakeCount.counted') }}</dt>
              <dd data-test="review-counted">{{ line.counted === null ? t('stocktakeCount.notCounted') : qty(line, line.counted) }}</dd>
              <template v-if="line.difference !== null">
                <dt>{{ isPosted ? t('stocktakeCount.appliedDifference') : t('stocktakeCount.difference') }}</dt><dd data-test="review-difference">{{ qty(line, line.difference) }}</dd>
              </template>
              <template v-if="line.counted !== null">
                <dt>{{ isPosted ? t('stocktakeCount.appliedValue') : t('stocktakeCount.valueImpact') }}</dt>
                <dd v-if="line.value_impact !== null"><MoneyText :amount="line.value_impact" data-test="review-value" /></dd>
                <dd v-else class="count-page__muted" data-test="review-cost-unknown">
                  <q-icon name="o_help_outline" size="20px" />
                  <span>{{ t('stocktakeCount.costUnknown') }}</span>
                </dd>
              </template>
            </dl>
          </li>
        </ul>
        <dl class="count-page__grid count-page__totals">
          <dt>{{ t('stocktakeCount.totalUp') }}</dt><dd><MoneyText :amount="store.summary.value_up" data-test="review-total-up" /></dd>
          <dt>{{ t('stocktakeCount.totalDown') }}</dt><dd><MoneyText :amount="store.summary.value_down" data-test="review-total-down" /></dd>
          <dt>{{ t('stocktakeCount.totalNet') }}</dt><dd><MoneyText :amount="store.summary.value_net" size="lg" data-test="review-total-net" /></dd>
        </dl>
        <p v-if="store.summary.uncounted_lines > 0" class="count-page__hint" data-test="review-uncounted">
          <q-icon name="o_info" size="20px" />
          <span>{{ t('stocktakeCount.uncountedNote', { count: store.summary.uncounted_lines }) }}</span>
        </p>
        <p v-if="store.summary.lines_without_cost > 0" class="count-page__hint" data-test="review-without-cost">
          <q-icon name="o_info" size="20px" />
          <span>{{ t('stocktakeCount.withoutCostNote', { count: store.summary.lines_without_cost }) }}</span>
        </p>
      </section>

      <div v-if="store.isCounting" class="count-page__bar">
        <div v-if="confirming === 'post'" class="count-page__confirm" role="alertdialog" data-test="count-post-confirm">
          <p>{{ t('stocktakeCount.postConfirm', { number: review.stocktake.number }) }}</p>
          <AppButton variant="secondary" :label="t('stocktakeCount.back')" data-test="count-post-back" @click="confirming = null" />
          <AppButton :label="t('stocktakeCount.confirm')" :loading="store.busy" :disabled="store.working" data-test="count-post-yes" @click="confirmPost" />
        </div>
        <div v-else-if="confirming === 'cancel'" class="count-page__confirm" role="alertdialog" data-test="count-cancel-confirm">
          <p>{{ t('stocktakeCount.cancelConfirm') }}</p>
          <AppButton variant="secondary" :label="t('stocktakeCount.back')" @click="confirming = null" />
          <AppButton variant="danger" :label="t('stocktakeCount.cancelYes')" :loading="store.busy" :disabled="store.working" data-test="count-cancel-yes" @click="confirmCancel" />
        </div>
        <template v-else>
          <AppButton variant="quiet" icon="o_block" :label="t('stocktakeCount.cancel')" :disabled="store.working" data-test="count-cancel" @click="confirming = 'cancel'" />
          <AppButton size="lg" block icon="o_check" :label="t('stocktakeCount.post')" :disabled="store.working || store.summary.counted_lines === 0" data-test="count-post" @click="tab = 'review'; confirming = 'post'" />
        </template>
      </div>
    </template>
  </q-page>
</template>

<style scoped>
.count-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-3); max-width: 720px; }
.count-page__h { margin: 0; font-size: var(--text-md); }
.count-page__progress { margin: 0; font-size: var(--text-lg); font-weight: 600; }
.count-page__scan, .count-page__weigh, .count-page__review, .count-page__confirm, .count-page__bar { display: flex; flex-direction: column; gap: var(--space-2); }
.count-page__weigh { padding: var(--space-3); border: 1px solid var(--attention); border-radius: var(--radius-md); background: var(--surface); }
.count-page__tabs, .count-page__filters { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.count-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.count-page__field input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.count-page__muted, .count-page__error, .count-page__hint { display: flex; align-items: center; gap: var(--space-2); margin: 0; flex-wrap: wrap; }
.count-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.count-page__error { color: var(--danger); }
.count-page__hint { color: var(--attention); font-size: var(--text-sm); }
.count-page__ok { margin: 0; color: var(--primary); font-size: var(--text-sm); }
.count-page__lines { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.count-page__line { display: flex; flex-direction: column; gap: var(--space-2); min-height: 56px; padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.count-page__line--negative { border-color: var(--danger); }
.count-page__grid { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); margin: 0; font-size: var(--text-sm); }
.count-page__grid dd { margin: 0; text-align: right; }
.count-page__totals { padding-top: var(--space-2); border-top: 1px solid var(--line); }
.count-page__bar { position: sticky; bottom: 0; padding: var(--space-3) 0; background: var(--ground); border-top: 1px solid var(--line); }
.count-page__confirm p { margin: 0; }
@media (max-width: 599px) {
  .count-page__filters { flex-wrap: nowrap; }
  .count-page__filters :deep(.app-button), .count-page__tabs :deep(.app-button) { flex: 1 1 auto; min-width: 0; padding: 0 var(--space-1); font-size: var(--text-sm); white-space: nowrap; }
  .count-page__line { display: grid; grid-template-columns: minmax(0, 1fr) 6.5rem; align-items: center; gap: 0 var(--space-3); padding: var(--space-2) var(--space-3); }
  .count-page__line > strong { grid-column: 1; font-size: var(--text-sm); }
  .count-page__line > .count-page__muted { grid-column: 1; font-size: var(--text-xs); }
  .count-page__line > .count-page__field { grid-column: 2; grid-row: 1 / span 2; }
  .count-page__line > .count-page__field > span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  .count-page__line > .count-page__field input { width: 100%; min-width: 0; box-sizing: border-box; text-align: right; }
  .count-page__review .count-page__line { display: flex; align-items: stretch; gap: var(--space-2); }
  .count-page__review .count-page__line > strong { font-size: var(--text-md); }
  .count-page__bar { gap: var(--space-1); padding: var(--space-2) 0; }
  .count-page__bar > :deep(.app-button--quiet) { min-height: 36px; font-size: var(--text-sm); }
  .count-page__confirm { display: grid; grid-template-columns: 1fr 1fr; }
  .count-page__confirm p { grid-column: 1 / -1; font-size: var(--text-sm); }
  .count-page__confirm :deep(.app-button) { min-width: 0; padding: 0 var(--space-2); }
}
</style>
