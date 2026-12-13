<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { translateErrorCode } from '../../../core/i18n/errors'
import { parseUnitCost, signedTotal, useReceiptStore, useSuppliersStore } from '../../../core/stores/receiving'
import type { ReceiptLine } from '../../../core/api/receiving'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import BarcodeScanner from '../../base/BarcodeScanner.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import ReceiptStatusPill from './ReceiptStatusPill.vue'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const store = useReceiptStore()
const suppliers = useSuppliersStore()
const searchText = ref('')
const confirming = ref<'post' | 'delete' | null>(null)
const reversing = ref(false)
const reason = ref('')
const postedNow = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null

const receipt = computed(() => store.receipt)
const costHintLine = ref<string | null>(null)
const supplierOptions = computed(() => suppliers.items.filter((item) => item.active || item.id === receipt.value?.supplier_id))
const errorText = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))

function nameOf(line: ReceiptLine): string {
  return store.products[line.product_id]?.name_uz ?? line.product_id
}

function load() {
  postedNow.value = false
  confirming.value = null
  reversing.value = false
  reason.value = ''
  void store.load(String(route.params.id))
}

function onSearch() {
  if (timer) clearTimeout(timer)
  timer = setTimeout(() => void store.search(searchText.value), 300)
}

async function addFromSearch(id: string) {
  const product = store.searchItems.find((item) => item.id === id)
  if (!product) return
  if (await store.addProduct(product)) {
    searchText.value = ''
    void store.search('')
  }
}

function onQty(line: ReceiptLine, event: Event) {
  const value = (event.target as HTMLInputElement).value.trim().replace(',', '.')
  if (value && value !== line.qty) void store.updateLine(line.id, { qty: value })
}

function onCost(line: ReceiptLine, event: Event) {
  const input = event.target as HTMLInputElement
  if (!input.value.trim()) {
    input.value = String(line.unit_cost)
    return
  }
  const value = parseUnitCost(input.value)
  if (value === null) {
    input.value = String(line.unit_cost)
    costHintLine.value = line.id
    return
  }
  costHintLine.value = null
  if (value !== line.unit_cost) void store.updateLine(line.id, { unit_cost: value })
}

function onExpiry(line: ReceiptLine, event: Event) {
  const value = (event.target as HTMLInputElement).value || null
  if (value !== line.expiry_date) void store.updateLine(line.id, { expiry_date: value })
}

function onSupplier(event: Event) {
  void store.setSupplier((event.target as HTMLSelectElement).value || null)
}

async function confirmPost() {
  if (await store.post()) postedNow.value = true
  confirming.value = null
}

async function confirmDelete() {
  if (await store.remove()) await router.replace({ name: 'admin-receipts' })
  confirming.value = null
}

async function confirmReverse() {
  const id = await store.reverse(reason.value)
  if (id) await router.push({ name: 'admin-receipt', params: { id } })
}

function openReceipt(id: string | null) {
  if (id) void router.push({ name: 'admin-receipt', params: { id } })
}

watch(() => route.params.id, (id) => {
  if (id) load()
})

onMounted(() => {
  load()
  void suppliers.load('')
})

onBeforeUnmount(() => {
  if (timer) clearTimeout(timer)
  store.$reset()
})
</script>

<template>
  <q-page class="receipt-page">
    <p v-if="store.state === 'loading' && !receipt" class="receipt-page__status" data-test="receipt-loading">
      <q-spinner size="20px" />
      <span>{{ t('receiptEditor.loading') }}</span>
    </p>
    <p v-else-if="store.state === 'error'" class="receipt-page__error" role="alert" data-test="receipt-load-error">
      <span>{{ t('receiptEditor.loadError') }}</span>
      <span>{{ errorText }}</span>
    </p>
    <template v-else-if="receipt">
      <AdminPageHeader :title="t('receiptEditor.title', { number: receipt.number })" />
      <ReceiptStatusPill :status="receipt.status" />

      <label class="receipt-page__field">
        <span>{{ t('receiptEditor.supplier') }}</span>
        <select :value="receipt.supplier_id ?? ''" :disabled="!store.isDraft || store.working" data-test="receipt-supplier" @change="onSupplier">
          <option value="">{{ t('receiptsAdmin.noSupplier') }}</option>
          <option v-for="item in supplierOptions" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>

      <p v-if="!store.isDraft" class="receipt-page__muted" data-test="receipt-readonly">
        <q-icon name="o_lock" size="20px" />
        <span>{{ t('receiptEditor.readOnly') }}</span>
      </p>
      <p v-if="postedNow" class="receipt-page__ok" role="status" data-test="receipt-posted">{{ t('receiptEditor.posted') }}</p>
      <p v-if="receipt.reversed_by_id" class="receipt-page__muted" data-test="receipt-reversed-by">
        <AppButton variant="quiet" icon="o_undo" :label="t('receiptEditor.openCounter')" data-test="receipt-open-counter" @click="openReceipt(receipt.reversed_by_id)" />
      </p>
      <p v-if="receipt.reverses_id" class="receipt-page__muted" data-test="receipt-reverses">
        <span>{{ t('receiptEditor.reverses') }}</span>
        <AppButton variant="quiet" icon="o_open_in_new" :label="t('receiptEditor.openOriginal')" data-test="receipt-open-original" @click="openReceipt(receipt.reverses_id)" />
      </p>

      <section v-if="store.isDraft" class="receipt-page__add" data-test="receipt-add">
        <h2 class="receipt-page__h">{{ t('receiptEditor.addByScan') }}</h2>
        <BarcodeScanner @scanned="store.scan($event)" />
        <p v-if="store.unknownCode" class="receipt-page__error" role="alert" data-test="receipt-unknown">
          <q-icon name="o_help_outline" size="20px" />
          <span>{{ t('receiptEditor.unknown', { code: store.unknownCode }) }}</span>
          <router-link :to="{ name: 'admin-scan' }" data-test="receipt-unknown-link">{{ t('receiptEditor.unknownLink') }}</router-link>
        </p>
        <label class="receipt-page__field">
          <span>{{ t('receiptEditor.search') }}</span>
          <input v-model="searchText" type="search" autocomplete="off" data-test="receipt-search" @input="onSearch" @keydown.enter.prevent>
        </label>
        <p v-if="store.searchState === 'loading'" class="receipt-page__status"><q-spinner size="20px" /><span>{{ t('base.loading') }}</span></p>
        <p v-else-if="store.searchState === 'error'" class="receipt-page__error" role="alert" data-test="receipt-search-error">{{ t('receiptEditor.searchError') }}</p>
        <p v-else-if="store.searchState === 'ready' && store.searchItems.length === 0" class="receipt-page__muted" data-test="receipt-search-empty">{{ t('receiptEditor.searchEmpty') }}</p>
        <ul v-else-if="store.searchState === 'ready'" class="receipt-page__results">
          <li v-for="item in store.searchItems" :key="item.id" class="receipt-page__result" data-test="receipt-search-result">
            <span>{{ item.name_uz }}</span>
            <AppButton variant="secondary" :label="t('receiptEditor.add')" :aria-label="t('receiptEditor.addTo', { name: item.name_uz })" :disabled="store.working" data-test="receipt-search-add" @click="addFromSearch(item.id)" />
          </li>
        </ul>
      </section>

      <p v-if="errorText" class="receipt-page__error" role="alert" data-test="receipt-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ errorText }}</span>
      </p>

      <EmptyState v-if="receipt.lines.length === 0" :text="t('receiptEditor.noLines')" data-test="receipt-no-lines" />
      <ul v-else class="receipt-page__lines">
        <li v-for="line in receipt.lines" :key="line.id" class="receipt-page__line" :class="{ 'receipt-page__line--expiry': store.products[line.product_id]?.track_expiry }" data-test="receipt-line">
          <div class="receipt-page__line-head">
            <strong data-test="receipt-line-name">{{ nameOf(line) }}</strong>
            <AppButton v-if="store.isDraft" variant="quiet" icon="o_delete" :label="t('receiptEditor.removeLine', { name: nameOf(line) })" :disabled="store.working" data-test="receipt-line-remove" @click="store.removeLine(line.id)" />
          </div>
          <div class="receipt-page__line-fields">
            <label class="receipt-page__field">
              <span>{{ t('receiptEditor.qty') }}</span>
              <input :value="line.qty" type="number" inputmode="decimal" :step="store.products[line.product_id]?.step ?? '1'" :min="store.products[line.product_id]?.step ?? '0'" :disabled="!store.isDraft || store.working" data-test="receipt-line-qty" @change="onQty(line, $event)">
            </label>
            <label class="receipt-page__field">
              <span>{{ t('receiptEditor.cost') }}</span>
              <input :value="line.unit_cost" type="number" inputmode="numeric" min="0" step="1" :disabled="!store.isDraft || store.working" data-test="receipt-line-cost" @change="onCost(line, $event)">
            </label>
            <label class="receipt-page__field">
              <span>{{ t('receiptEditor.expiry') }}</span>
              <input :value="line.expiry_date ?? ''" type="date" :disabled="!store.isDraft || store.working" data-test="receipt-line-expiry" @change="onExpiry(line, $event)">
            </label>
          </div>
          <p v-if="costHintLine === line.id" class="receipt-page__error" role="alert" data-test="receipt-line-cost-hint">
            <q-icon name="o_error" size="20px" />
            <span>{{ t('receiptEditor.costHint') }}</span>
          </p>
          <p v-if="store.products[line.product_id]?.track_expiry" class="receipt-page__hint" data-test="receipt-line-expiry-tracked">
            <q-icon name="o_event" size="20px" />
            <span>{{ t('receiptEditor.expiryTracked') }}</span>
          </p>
          <div class="receipt-page__line-total">
            <span>{{ t('receiptEditor.lineTotal') }}</span>
            <MoneyText :amount="line.total" data-test="receipt-line-total" />
          </div>
        </li>
      </ul>

      <div class="receipt-page__bar">
        <div class="receipt-page__total">
          <span>{{ t('receiptEditor.total') }}</span>
          <MoneyText :amount="signedTotal(receipt)" size="lg" data-test="receipt-total" />
        </div>
        <template v-if="store.isDraft">
          <div v-if="confirming === 'post'" class="receipt-page__confirm" role="alertdialog" data-test="receipt-post-confirm">
            <p>{{ t('receiptEditor.postConfirm', { number: receipt.number }) }}</p>
            <AppButton variant="secondary" :label="t('receiptEditor.cancel')" data-test="receipt-post-cancel" @click="confirming = null" />
            <AppButton :label="t('receiptEditor.confirm')" :loading="store.working" data-test="receipt-post-yes" @click="confirmPost" />
          </div>
          <div v-else-if="confirming === 'delete'" class="receipt-page__confirm" role="alertdialog" data-test="receipt-delete-confirm">
            <p>{{ t('receiptEditor.deleteConfirm') }}</p>
            <AppButton variant="secondary" :label="t('receiptEditor.cancel')" @click="confirming = null" />
            <AppButton variant="danger" :label="t('receiptEditor.confirmDelete')" :loading="store.working" data-test="receipt-delete-yes" @click="confirmDelete" />
          </div>
          <div v-else class="receipt-page__actions">
            <AppButton variant="quiet" icon="o_delete" :label="t('receiptEditor.delete')" :disabled="store.working" data-test="receipt-delete" @click="confirming = 'delete'" />
            <AppButton size="lg" block icon="o_check" :label="t('receiptEditor.post')" :disabled="store.working || receipt.lines.length === 0" data-test="receipt-post" @click="confirming = 'post'" />
          </div>
        </template>
        <template v-else-if="receipt.status === 'posted' && !receipt.reverses_id">
          <form v-if="reversing" class="receipt-page__confirm" data-test="receipt-reverse-form" @submit.prevent="confirmReverse">
            <label class="receipt-page__field">
              <span>{{ t('receiptEditor.reverseReason') }}</span>
              <input v-model="reason" required data-test="receipt-reverse-reason">
            </label>
            <AppButton variant="secondary" :label="t('receiptEditor.cancel')" @click="reversing = false" />
            <AppButton type="submit" variant="danger" :label="t('receiptEditor.reverseConfirm')" :loading="store.working" :disabled="!reason.trim()" data-test="receipt-reverse-yes" />
          </form>
          <AppButton v-else size="lg" block variant="secondary" icon="o_undo" :label="t('receiptEditor.reverse')" data-test="receipt-reverse" @click="reversing = true" />
        </template>
      </div>
    </template>
  </q-page>
</template>

<style scoped>
.receipt-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-3); max-width: 720px; }
.receipt-page__h { margin: 0; font-size: var(--text-md); }
.receipt-page__add { display: flex; flex-direction: column; gap: var(--space-2); }
.receipt-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); flex: 1; min-width: 120px; }
.receipt-page__field input, .receipt-page__field select { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.receipt-page__status, .receipt-page__error, .receipt-page__muted, .receipt-page__hint { display: flex; align-items: center; gap: var(--space-2); margin: 0; flex-wrap: wrap; }
.receipt-page__error { color: var(--danger); }
.receipt-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.receipt-page__hint { color: var(--attention); font-size: var(--text-sm); }
.receipt-page__ok { margin: 0; color: var(--primary); font-size: var(--text-sm); }
.receipt-page__results, .receipt-page__lines { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.receipt-page__result { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); min-height: 56px; border-bottom: 1px solid var(--line); }
.receipt-page__line { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.receipt-page__line--expiry { border-color: var(--attention); }
.receipt-page__line-head, .receipt-page__line-total, .receipt-page__total { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.receipt-page__line-fields { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.receipt-page__bar { position: sticky; bottom: 0; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3) 0; background: var(--ground); border-top: 1px solid var(--line); }
.receipt-page__actions, .receipt-page__confirm { display: flex; flex-direction: column; gap: var(--space-2); }
.receipt-page__confirm p { margin: 0; }
@media (max-width: 599px) {
  .receipt-page__line { gap: var(--space-1); padding: var(--space-2) var(--space-3); }
  .receipt-page__field { min-width: 96px; font-size: var(--text-xs); }
  .receipt-page__field input, .receipt-page__field select { min-height: 42px; min-width: 0; width: 100%; box-sizing: border-box; padding: 0 var(--space-2); }
}
</style>
