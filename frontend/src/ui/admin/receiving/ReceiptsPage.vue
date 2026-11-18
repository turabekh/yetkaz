<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { formatAuditTime } from '../../../core/domain/audit'
import { receiptStatuses, type ReceiptStatus } from '../../../core/api/receiving'
import { translateErrorCode } from '../../../core/i18n/errors'
import { signedTotal, useReceiptsStore, useSuppliersStore } from '../../../core/stores/receiving'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import ReceiptStatusPill from './ReceiptStatusPill.vue'

const { t, locale } = useI18n()
const statusKeys: Record<ReceiptStatus, string> = { draft: 'receiptsAdmin.statusDraft', posted: 'receiptsAdmin.statusPosted', reversed: 'receiptsAdmin.statusReversed' }
const router = useRouter()
const store = useReceiptsStore()
const suppliers = useSuppliersStore()
const status = ref<ReceiptStatus | ''>(store.status ?? '')
const supplierId = ref<string>(store.supplierId ?? '')

const errorText = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))

function applyFilters() {
  void store.setFilters(status.value || null, supplierId.value || null)
}

async function create() {
  const id = await store.create()
  if (id) await router.push({ name: 'admin-receipt', params: { id } })
}

function open(id: string) {
  void router.push({ name: 'admin-receipt', params: { id } })
}

onMounted(() => {
  void store.load()
  void suppliers.load('')
})
</script>

<template>
  <q-page class="receipts-page">
    <AdminPageHeader :title="t('receiptsAdmin.title')" />
    <div class="receipts-page__filters">
      <label class="receipts-page__field">
        <span>{{ t('receiptsAdmin.status') }}</span>
        <select v-model="status" data-test="receipts-status" @change="applyFilters">
          <option value="">{{ t('receiptsAdmin.allStatuses') }}</option>
          <option v-for="item in receiptStatuses" :key="item" :value="item">{{ t(statusKeys[item]) }}</option>
        </select>
      </label>
      <label class="receipts-page__field">
        <span>{{ t('receiptsAdmin.supplier') }}</span>
        <select v-model="supplierId" data-test="receipts-supplier" @change="applyFilters">
          <option value="">{{ t('receiptsAdmin.allSuppliers') }}</option>
          <option v-for="item in suppliers.items" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
    </div>
    <p v-if="errorText" class="receipts-page__error" role="alert" data-test="receipts-action-error">{{ errorText }}</p>

    <p v-if="store.state === 'loading'" class="receipts-page__status" data-test="receipts-loading">
      <q-spinner size="20px" />
      <span>{{ t('base.loading') }}</span>
    </p>
    <p v-else-if="store.state === 'error'" class="receipts-page__error" role="alert" data-test="receipts-error">
      <span>{{ t('receiptsAdmin.error') }}</span>
      <AppButton variant="secondary" :label="t('receiptsAdmin.retry')" @click="store.load()" />
    </p>
    <EmptyState v-else-if="store.state === 'ready' && store.items.length === 0" :text="t('receiptsAdmin.empty')" data-test="receipts-empty" />
    <ul v-else class="receipts-page__list">
      <li v-for="item in store.items" :key="item.id">
        <button type="button" class="receipts-page__row" :aria-label="t('receiptsAdmin.open', { number: item.number })" data-test="receipt-row" @click="open(item.id)">
          <span class="receipts-page__main">
            <strong data-test="receipt-number">{{ t('receiptsAdmin.number', { number: item.number }) }}</strong>
            <span class="receipts-page__muted">{{ suppliers.nameOf(item.supplier_id) ?? t('receiptsAdmin.noSupplier') }}</span>
            <span class="receipts-page__muted">{{ formatAuditTime(item.created_at, locale) }}</span>
            <span class="receipts-page__muted" data-test="receipt-line-count">{{ t('receiptsAdmin.lines', { count: item.line_count }) }}</span>
            <span v-if="item.reverses_id" class="receipts-page__muted" data-test="receipt-reversal"><q-icon name="o_undo" size="16px" /><span>{{ t('receiptsAdmin.reversal') }}</span></span>
          </span>
          <ReceiptStatusPill :status="item.status" />
          <MoneyText :amount="signedTotal(item)" data-test="receipt-row-total" />
        </button>
      </li>
    </ul>
    <AppButton v-if="store.nextCursor !== null" variant="secondary" :label="t('receiptsAdmin.more')" :loading="store.loadingMore" data-test="receipts-more" @click="store.loadMore()" />
    <div class="receipts-page__bar">
      <AppButton icon="o_add" size="lg" block :label="t('receiptsAdmin.new')" :loading="store.creating" data-test="receipt-new" @click="create" />
    </div>
  </q-page>
</template>

<style scoped>
.receipts-page { padding: var(--space-4); padding-bottom: calc(var(--touch) + var(--space-6)); display: flex; flex-direction: column; gap: var(--space-3); max-width: 720px; }
.receipts-page__filters { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.receipts-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); flex: 1; min-width: 140px; }
.receipts-page__field select { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.receipts-page__status, .receipts-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; flex-wrap: wrap; }
.receipts-page__error { color: var(--danger); }
.receipts-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.receipts-page__list { list-style: none; margin: 0; padding: 0; }
.receipts-page__row { display: flex; align-items: center; gap: var(--space-2); width: 100%; min-height: 56px; padding: var(--space-2) 0; border: 0; border-bottom: 1px solid var(--line); background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.receipts-page__main { display: flex; flex-direction: column; flex: 1; }
.receipts-page__bar { position: sticky; bottom: 0; padding: var(--space-3) 0; background: var(--ground); }
</style>
