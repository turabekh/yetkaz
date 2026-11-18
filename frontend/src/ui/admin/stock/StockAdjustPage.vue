<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { translateErrorCode } from '../../../core/i18n/errors'
import { formatQty } from '../../../core/domain/quantity'
import { noteMaxLength, noteRequired, onHandAfter } from '../../../core/domain/stockChange'
import { writeoffReasons, type StockDocument } from '../../../core/api/stock'
import type { ProductUnit } from '../../../core/api/products'
import { useStockAdjustStore } from '../../../core/stores/stockAdjust'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import BarcodeScanner from '../../base/BarcodeScanner.vue'
import EmptyState from '../../base/EmptyState.vue'

const { t, locale } = useI18n()
const route = useRoute()
const store = useStockAdjustStore()
const searchText = ref('')
const tried = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null

const product = computed(() => store.product)
const unitLabel = (unit: ProductUnit | null | undefined) => t(`stockAdjust.units.${unit ?? 'piece'}`)
const qtyText = (qty: string, unit?: ProductUnit | null) => formatQty(qty, unitLabel(unit))
const errorText = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))
const needsNote = computed(() => noteRequired(store.mode, store.reason))
const shownProblems = computed(() => (tried.value ? store.problems : []))
const result = computed(() => store.result)
const level = computed(() => store.level)
const levelErrorText = computed(() => (store.levelErrorCode ? translateErrorCode(t, store.levelErrorCode) : ''))
const confirmAfter = computed(() => (level.value && store.signedQty ? onHandAfter(level.value.on_hand, store.signedQty) : null))
const dateFormat = computed(() => new Intl.DateTimeFormat(locale.value, { dateStyle: 'short', timeStyle: 'short' }))

function problemText(problem: string): string {
  return t(`stockAdjust.problems.${problem}`, { step: product.value ? qtyText(product.value.step, product.value.unit) : '' })
}

function docName(doc: StockDocument): string {
  const name = locale.value === 'ru' ? doc.name_ru : doc.name_uz
  return name ?? doc.product_id
}

function onSearch() {
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => void store.search(searchText.value), 300)
}

function pick(id: string) {
  store.pickFromSearch(id)
  searchText.value = ''
  tried.value = false
}

function review() {
  tried.value = true
  store.review()
}

function startAnother() {
  store.result = null
  tried.value = false
}

function prefill() {
  const id = route.query.product
  if (typeof id === 'string' && id) void store.prefill(id)
}

watch(() => route.query.product, prefill)

onMounted(() => {
  prefill()
  void store.loadDocuments()
})

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
  store.$reset()
})
</script>

<template>
  <q-page class="stock-page">
    <AdminPageHeader :title="t('stockAdjust.title')" :intro="t('stockAdjust.intro')" />

    <section class="stock-page__section" data-test="stock-pick">
      <h2 class="stock-page__h">{{ t('stockAdjust.pick') }}</h2>
      <BarcodeScanner @scanned="store.scan($event)" />
      <p v-if="store.unknownCode" class="stock-page__error" role="alert" data-test="stock-unknown">
        <q-icon name="o_help_outline" size="20px" />
        <span>{{ t('stockAdjust.unknown', { code: store.unknownCode }) }}</span>
        <router-link :to="{ name: 'admin-scan' }">{{ t('stockAdjust.unknownLink') }}</router-link>
      </p>
      <label class="stock-page__field">
        <span>{{ t('stockAdjust.search') }}</span>
        <input v-model="searchText" type="search" autocomplete="off" data-test="stock-search" @input="onSearch" @keydown.enter.prevent>
      </label>
      <p v-if="store.searchState === 'loading'" class="stock-page__muted"><q-spinner size="20px" /><span>{{ t('base.loading') }}</span></p>
      <p v-else-if="store.searchState === 'error'" class="stock-page__error" role="alert" data-test="stock-search-error">{{ t('stockAdjust.searchError') }}</p>
      <p v-else-if="store.searchState === 'ready' && store.searchItems.length === 0" class="stock-page__muted" data-test="stock-search-empty">{{ t('stockAdjust.searchEmpty') }}</p>
      <ul v-else-if="store.searchState === 'ready'" class="stock-page__list">
        <li v-for="item in store.searchItems" :key="item.id" class="stock-page__row" data-test="stock-search-result">
          <span>{{ item.name_uz }}</span>
          <AppButton variant="secondary" :label="t('stockAdjust.choose')" :aria-label="t('stockAdjust.chooseName', { name: item.name_uz })" data-test="stock-search-pick" @click="pick(item.id)" />
        </li>
      </ul>
      <p v-if="store.pickState === 'loading'" class="stock-page__muted" data-test="stock-product-loading"><q-spinner size="20px" /><span>{{ t('stockAdjust.loadingProduct') }}</span></p>
      <p v-else-if="store.pickState === 'error'" class="stock-page__error" role="alert" data-test="stock-product-error">{{ t('stockAdjust.productLoadError') }}</p>
      <div v-if="product" class="stock-page__picked" data-test="stock-product">
        <q-icon name="o_inventory_2" size="20px" />
        <strong data-test="stock-product-name">{{ product.name_uz }}</strong>
        <span v-if="store.levelState === 'loading'" class="stock-page__muted" data-test="stock-level-loading"><q-spinner size="20px" /><span>{{ t('stockAdjust.levelLoading') }}</span></span>
        <span v-else-if="level" class="stock-page__muted" data-test="stock-level">{{ t('stockAdjust.onHand', { onHand: qtyText(level.on_hand, product.unit), available: qtyText(level.available, product.unit) }) }}</span>
        <span v-else-if="store.levelState === 'error'" class="stock-page__error" role="alert" data-test="stock-level-error">
          <span>{{ t('stockAdjust.levelError', { reason: levelErrorText }) }}</span>
          <AppButton variant="quiet" :label="t('stockAdjust.retry')" data-test="stock-level-retry" @click="store.loadLevel()" />
        </span>
      </div>
      <EmptyState v-else-if="store.pickState !== 'loading'" :text="t('stockAdjust.noProduct')" data-test="stock-no-product" />
    </section>

    <section v-if="result" class="stock-page__section stock-page__ok" role="status" data-test="stock-success">
      <p class="stock-page__line"><q-icon name="o_check_circle" size="20px" /><strong>{{ t('stockAdjust.success') }}</strong></p>
      <p class="stock-page__line" data-test="stock-before-after">{{ t('stockAdjust.beforeAfter', { before: qtyText(result.before, result.document.unit), after: qtyText(result.level.on_hand, result.document.unit) }) }}</p>
      <AppButton variant="secondary" :label="t('stockAdjust.another')" data-test="stock-another" @click="startAnother" />
    </section>

    <section v-else-if="product && store.confirming" class="stock-page__section stock-page__confirm" data-test="stock-confirm">
      <h2 class="stock-page__h">{{ t('stockAdjust.confirmTitle') }}</h2>
      <p class="stock-page__line">{{ t('stockAdjust.confirmProduct', { name: product.name_uz }) }}</p>
      <p class="stock-page__line" data-test="stock-confirm-change">{{ t('stockAdjust.confirmChange', { qty: qtyText(store.signedQty ?? '0', product.unit) }) }}</p>
      <p v-if="store.mode === 'writeoff' && store.reason" class="stock-page__line" data-test="stock-confirm-reason">{{ t('stockAdjust.confirmReason', { reason: t(`stockAdjust.reasons.${store.reason}`) }) }}</p>
      <p v-if="store.note.trim()" class="stock-page__line">{{ t('stockAdjust.confirmNote', { note: store.note.trim() }) }}</p>
      <p v-if="level && confirmAfter" class="stock-page__line" data-test="stock-confirm-before-after">{{ t('stockAdjust.beforeAfter', { before: qtyText(level.on_hand, product.unit), after: qtyText(confirmAfter, product.unit) }) }}</p>
      <p v-if="errorText" class="stock-page__error" role="alert" data-test="stock-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ errorText }}</span>
      </p>
      <div class="stock-page__bar">
        <AppButton block :label="t('stockAdjust.submit')" :loading="store.submitting" :disabled="store.submitting" data-test="stock-submit" @click="store.submit()" />
        <AppButton block variant="quiet" :label="t('stockAdjust.edit')" :disabled="store.submitting" data-test="stock-edit" @click="store.confirming = false" />
      </div>
    </section>

    <section v-else-if="product" class="stock-page__section" data-test="stock-form">
      <div class="stock-page__chips" role="radiogroup" :aria-label="t('stockAdjust.mode')">
        <button type="button" role="radio" class="stock-page__chip" :aria-checked="store.mode === 'writeoff'" data-test="stock-mode-writeoff" @click="store.setMode('writeoff')">
          <q-icon :name="store.mode === 'writeoff' ? 'o_radio_button_checked' : 'o_radio_button_unchecked'" size="20px" />
          <span>{{ t('stockAdjust.modeWriteoff') }}</span>
        </button>
        <button type="button" role="radio" class="stock-page__chip" :aria-checked="store.mode === 'adjust'" data-test="stock-mode-adjust" @click="store.setMode('adjust')">
          <q-icon :name="store.mode === 'adjust' ? 'o_radio_button_checked' : 'o_radio_button_unchecked'" size="20px" />
          <span>{{ t('stockAdjust.modeAdjust') }}</span>
        </button>
      </div>

      <div v-if="store.mode === 'writeoff'" class="stock-page__chips" role="radiogroup" :aria-label="t('stockAdjust.reason')">
        <button v-for="reason in writeoffReasons" :key="reason" type="button" role="radio" class="stock-page__chip" :aria-checked="store.reason === reason" :data-test="`stock-reason-${reason}`" @click="store.reason = reason">
          <q-icon :name="store.reason === reason ? 'o_check' : 'o_circle'" size="20px" />
          <span>{{ t(`stockAdjust.reasons.${reason}`) }}</span>
        </button>
      </div>
      <div v-else class="stock-page__chips" role="radiogroup" :aria-label="t('stockAdjust.direction')">
        <button type="button" role="radio" class="stock-page__chip" :aria-checked="store.direction === 'up'" data-test="stock-direction-up" @click="store.direction = 'up'">
          <q-icon name="o_add" size="20px" />
          <span>{{ t('stockAdjust.up') }}</span>
        </button>
        <button type="button" role="radio" class="stock-page__chip" :aria-checked="store.direction === 'down'" data-test="stock-direction-down" @click="store.direction = 'down'">
          <q-icon name="o_remove" size="20px" />
          <span>{{ t('stockAdjust.down') }}</span>
        </button>
      </div>

      <label class="stock-page__field">
        <span>{{ t('stockAdjust.qty') }}</span>
        <input v-model="store.qty" type="text" inputmode="decimal" autocomplete="off" data-test="stock-qty" @keydown.enter.prevent>
        <small class="stock-page__muted">{{ t('stockAdjust.stepHint', { step: qtyText(product.step, product.unit) }) }}</small>
      </label>
      <label class="stock-page__field">
        <span>{{ needsNote ? t('stockAdjust.noteRequired') : t('stockAdjust.noteOptional') }}</span>
        <textarea v-model="store.note" rows="2" :maxlength="noteMaxLength" data-test="stock-note" />
      </label>

      <ul v-if="shownProblems.length" class="stock-page__problems" role="alert" data-test="stock-problems">
        <li v-for="problem in shownProblems" :key="problem" :data-test="`stock-problem-${problem}`">
          <q-icon name="o_error" size="20px" />
          <span>{{ problemText(problem) }}</span>
        </li>
      </ul>
      <div class="stock-page__bar">
        <AppButton block :label="t('stockAdjust.review')" data-test="stock-review" @click="review" />
      </div>
    </section>

    <section class="stock-page__section" data-test="stock-documents">
      <h2 class="stock-page__h">{{ t('stockAdjust.recent') }}</h2>
      <p v-if="store.documentsState === 'loading' || store.documentsState === 'idle'" class="stock-page__muted" data-test="stock-documents-loading"><q-spinner size="20px" /><span>{{ t('stockAdjust.recentLoading') }}</span></p>
      <p v-else-if="store.documentsState === 'error'" class="stock-page__error" role="alert" data-test="stock-documents-error">
        <span>{{ t('stockAdjust.recentError') }}</span>
        <AppButton variant="quiet" :label="t('stockAdjust.retry')" data-test="stock-documents-retry" @click="store.loadDocuments()" />
      </p>
      <EmptyState v-else-if="store.documents.length === 0" :text="t('stockAdjust.recentEmpty')" data-test="stock-documents-empty" />
      <template v-else>
        <ul class="stock-page__list">
          <li v-for="doc in store.documents" :key="doc.id" class="stock-page__doc" data-test="stock-document">
            <div class="stock-page__line">
              <q-icon :name="doc.kind === 'writeoff' ? 'o_remove_shopping_cart' : 'o_tune'" size="20px" />
              <strong>{{ t(`stockAdjust.kinds.${doc.kind}`) }}</strong>
              <span>{{ docName(doc) }}</span>
              <span data-test="stock-document-qty">{{ qtyText(doc.qty, doc.unit) }}</span>
            </div>
            <div class="stock-page__line stock-page__muted">
              <span v-if="doc.reason">{{ t(`stockAdjust.reasons.${doc.reason}`) }}</span>
              <span v-if="doc.note">{{ doc.note }}</span>
              <span>{{ dateFormat.format(new Date(doc.created_at)) }}</span>
            </div>
          </li>
        </ul>
        <p v-if="store.moreErrorCode" class="stock-page__error" role="alert" data-test="stock-more-error">{{ translateErrorCode(t, store.moreErrorCode) }}</p>
        <AppButton v-if="store.nextCursor" variant="secondary" :label="t('stockAdjust.loadMore')" :loading="store.loadingMore" :disabled="store.loadingMore" data-test="stock-load-more" @click="store.loadMore()" />
      </template>
    </section>
  </q-page>
</template>

<style scoped>
.stock-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); max-width: 720px; }
.stock-page__section { display: flex; flex-direction: column; gap: var(--space-2); }
.stock-page__h { margin: 0; font-size: var(--text-md); }
.stock-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.stock-page__field input, .stock-page__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.stock-page__muted { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--ink-2); font-size: var(--text-sm); flex-wrap: wrap; }
.stock-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); flex-wrap: wrap; }
.stock-page__ok { color: var(--primary); }
.stock-page__line { display: flex; align-items: center; gap: var(--space-2); margin: 0; flex-wrap: wrap; }
.stock-page__picked { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.stock-page__chips { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.stock-page__chip { display: inline-flex; align-items: center; gap: var(--space-1); min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); font: inherit; cursor: pointer; }
.stock-page__chip[aria-checked='true'] { border-color: var(--primary); color: var(--primary); font-weight: 600; }
.stock-page__list, .stock-page__problems { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.stock-page__problems li { display: flex; align-items: center; gap: var(--space-2); color: var(--danger); font-size: var(--text-sm); }
.stock-page__row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); min-height: 56px; border-bottom: 1px solid var(--line); }
.stock-page__doc { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-2) 0; border-bottom: 1px solid var(--line); }
.stock-page__bar { position: sticky; bottom: 0; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3) 0; background: var(--ground); }
</style>
