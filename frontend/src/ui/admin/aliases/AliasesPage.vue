<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AdminPageHeader from '../AdminPageHeader.vue'
import type { AdminAlias } from '../../../core/api/aliases'
import { formatAuditTime } from '../../../core/domain/audit'
import { localName } from '../../../core/domain/catalog'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useAliasesStore, type AliasProductRef, type AliasSourceFilter } from '../../../core/stores/aliases'
import AppButton from '../../base/AppButton.vue'
import DataTable, { type DataColumn } from '../../base/DataTable.vue'
import EmptyState from '../../base/EmptyState.vue'
import StatusPill from '../../base/StatusPill.vue'
import AliasProductPicker from './AliasProductPicker.vue'

const { t, locale } = useI18n()
const aliases = useAliasesStore()
const confirmId = ref<string | null>(null)

const columns = computed<DataColumn[]>(() => [
  { key: 'text', label: t('aliases.colText') },
  { key: 'product', label: t('aliases.colProduct') },
  { key: 'source', label: t('aliases.colSource') },
  { key: 'hits', label: t('aliases.colHits'), numeric: true },
  { key: 'lastUsed', label: t('aliases.colLastUsed') },
  { key: 'actions', label: t('aliases.colActions') }
])

const sources: readonly AliasSourceFilter[] = ['all', 'learned', 'manual']

const errorText = computed(() => (aliases.errorCode ? translateErrorCode(t, aliases.errorCode) : ''))

function sourceLabel(source: AliasSourceFilter): string {
  return source === 'all' ? t('aliases.any') : t(`aliases.sourceValue.${source}`)
}

function productName(alias: AdminAlias): string {
  return localName({ name_uz: alias.product_name_uz, name_ru: alias.product_name_ru }, locale.value)
}

function lastUsed(alias: AdminAlias): string {
  return alias.last_used_at ? formatAuditTime(alias.last_used_at, locale.value) : t('aliases.never')
}

function rowErrorFor(id: string): string {
  return aliases.rowError?.id === id ? translateErrorCode(t, aliases.rowError.code) : ''
}

function resultFor(id: string): string {
  return aliases.result?.id === id ? t(`aliases.result.${aliases.result.kind}`) : ''
}

function onQuery(event: Event) {
  aliases.setQuery((event.target as HTMLInputElement).value)
}

function onSource(event: Event) {
  void aliases.setSource((event.target as HTMLSelectElement).value as AliasSourceFilter)
}

function onDraftText(event: Event) {
  aliases.setDraftText((event.target as HTMLInputElement).value)
}

function pickFilterProduct(product: AliasProductRef) {
  void aliases.setProductFilter(product)
}

function pickDraftProduct(product: AliasProductRef) {
  aliases.setDraftProduct(product)
}

function edit(id: string) {
  confirmId.value = null
  aliases.startEdit(id)
}

async function confirmDelete(id: string) {
  const ok = await aliases.remove(id)
  if (ok && confirmId.value === id) confirmId.value = null
}

const deletedNotice = computed(() => (aliases.result?.kind === 'deleted' ? t('aliases.result.deleted') : ''))

onMounted(() => {
  void aliases.search()
})
</script>

<template>
  <q-page class="aliases-page">
    <AdminPageHeader :title="t('aliases.title')" />

    <div class="aliases-filters" role="search" :aria-label="t('aliases.filters')" data-test="alias-filters">
      <label class="aliases-filters__field">
        <span>{{ t('aliases.search') }}</span>
        <input
          type="search"
          :value="aliases.filters.q"
          :placeholder="t('aliases.searchPlaceholder')"
          data-test="filter-q"
          @input="onQuery"
          @keydown.enter.prevent="aliases.search()"
        >
      </label>
      <label class="aliases-filters__field">
        <span>{{ t('aliases.source') }}</span>
        <select :value="aliases.filters.source" data-test="filter-source" @change="onSource">
          <option v-for="source in sources" :key="source" :value="source">{{ sourceLabel(source) }}</option>
        </select>
      </label>
      <div class="aliases-filters__field">
        <div v-if="aliases.filters.product" class="aliases-filters__chip" data-test="filter-product">
          <span>{{ localName(aliases.filters.product, locale) }}</span>
          <AppButton
            variant="quiet"

            icon="o_close"
            icon-only
            :label="t('aliases.clearProduct')"
            data-test="filter-product-clear"
            @click="aliases.setProductFilter(null)"
          />
        </div>
        <AliasProductPicker v-else :label="t('aliases.product')" @pick="pickFilterProduct" />
      </div>
      <div class="aliases-filters__actions">
        <AppButton :label="t('aliases.apply')" :loading="aliases.state === 'loading'" data-test="filter-apply" @click="aliases.search()" />
        <AppButton variant="quiet" :label="t('aliases.reset')" data-test="filter-reset" @click="aliases.resetFilters()" />
      </div>
    </div>

    <p v-if="deletedNotice" class="aliases-page__note" role="status" data-test="alias-deleted">{{ deletedNotice }}</p>
    <p v-if="aliases.notice" class="aliases-page__note" role="alert" data-test="alias-notice">{{ translateErrorCode(t, aliases.notice) }}</p>

    <div v-if="aliases.state === 'loading' || aliases.state === 'idle'" class="aliases-page__status" data-test="aliases-loading">
      <q-spinner size="24px" />
      <span>{{ t('aliases.loading') }}</span>
    </div>
    <div v-else-if="aliases.state === 'error'" class="aliases-page__error" role="alert" data-test="aliases-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ errorText }}</span>
      <AppButton variant="secondary" :label="t('aliases.retry')" data-test="aliases-retry" @click="aliases.load()" />
    </div>
    <EmptyState v-else-if="aliases.items.length === 0" :text="t('aliases.empty')" icon="o_spellcheck" data-test="aliases-empty" />
    <template v-else>
      <DataTable :columns="columns" :rows="aliases.items">
        <template #cell-text="{ row }">
          <input
            v-if="aliases.draft?.id === row.id"
            class="aliases-page__input"
            :value="aliases.draft.text"
            :aria-label="t('aliases.textLabel')"
            maxlength="60"
            data-test="edit-text"
            @input="onDraftText"
            @keydown.enter.prevent="aliases.saveEdit()"
          >
          <span v-else data-test="alias-text">{{ row.text }}</span>
        </template>
        <template #cell-product="{ row }">
          <div v-if="aliases.draft?.id === row.id" class="aliases-page__edit-product">
            <span data-test="edit-product">{{ localName(aliases.draft.product, locale) }}</span>
            <AliasProductPicker :label="t('aliases.product')" @pick="pickDraftProduct" />
          </div>
          <span v-else data-test="alias-product">{{ productName(row) }}</span>
        </template>
        <template #cell-source="{ row }">
          <StatusPill
            :tone="row.source === 'manual' ? 'done' : 'info'"
            :icon="row.source === 'manual' ? 'o_edit' : 'o_school'"
            :label="t(`aliases.sourceValue.${row.source}`)"
            data-test="alias-source"
          />
        </template>
        <template #cell-hits="{ row }"><span data-test="alias-hits">{{ row.hits }}</span></template>
        <template #cell-lastUsed="{ row }">{{ lastUsed(row) }}</template>
        <template #cell-actions="{ row }">
          <div class="aliases-page__actions" @click.stop>
            <template v-if="aliases.draft?.id === row.id">
              <AppButton :label="t('aliases.save')" :loading="aliases.pendingId === row.id" data-test="edit-save" @click="aliases.saveEdit()" />
              <AppButton variant="quiet" :label="t('aliases.cancel')" data-test="edit-cancel" @click="aliases.cancelEdit()" />
            </template>
            <template v-else-if="confirmId === row.id">
              <span class="aliases-page__confirm" data-test="delete-confirm">{{ t('aliases.confirmDelete', { text: row.text }) }}</span>
              <AppButton

                variant="danger"
                :label="t('aliases.confirmYes')"
                :loading="aliases.pendingId === row.id"
                data-test="delete-yes"
                @click="confirmDelete(row.id)"
              />
              <AppButton variant="quiet" :label="t('aliases.cancel')" data-test="delete-no" @click="confirmId = null" />
            </template>
            <template v-else>
              <AppButton variant="secondary" :label="t('aliases.edit')" :disabled="aliases.pendingId !== null" data-test="alias-edit" @click="edit(row.id)" />
              <AppButton
                v-if="row.source === 'learned'"

                variant="secondary"
                :label="t('aliases.promote')"
                :loading="aliases.pendingId === row.id"
                :disabled="aliases.pendingId !== null"
                data-test="alias-promote"
                @click="aliases.promote(row.id)"
              />
              <AppButton variant="quiet" :label="t('aliases.delete')" :disabled="aliases.pendingId !== null" data-test="alias-delete" @click="confirmId = row.id" />
            </template>
            <p v-if="rowErrorFor(row.id)" class="aliases-page__row-error" role="alert" data-test="alias-row-error">{{ rowErrorFor(row.id) }}</p>
            <p v-else-if="resultFor(row.id)" class="aliases-page__row-result" role="status" data-test="alias-row-result">{{ resultFor(row.id) }}</p>
          </div>
        </template>
      </DataTable>
      <div class="aliases-page__paging">
        <span data-test="aliases-total">{{ t('aliases.total', { n: aliases.total }) }}</span>
        <AppButton
          variant="quiet"
          icon="o_chevron_left"
          icon-only
          :label="t('aliases.prev')"
          :disabled="!aliases.hasPrev"
          data-test="page-prev"
          @click="aliases.goToPage(aliases.page - 1)"
        />
        <span data-test="aliases-page-of">{{ t('aliases.pageOf', { page: aliases.page, pages: aliases.pageCount }) }}</span>
        <AppButton
          variant="quiet"
          icon="o_chevron_right"
          icon-only
          :label="t('aliases.next')"
          :disabled="!aliases.hasNext"
          data-test="page-next"
          @click="aliases.goToPage(aliases.page + 1)"
        />
      </div>
    </template>
  </q-page>
</template>

<style scoped>
.aliases-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.aliases-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--space-3);
  padding: var(--space-3);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
}
.aliases-filters__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-xs); color: var(--ink-2); min-width: 0; flex: 1 1 150px; }
.aliases-filters__field select,
.aliases-filters__field input,
.aliases-page__input {
  min-height: var(--touch);
  padding: 0 var(--space-2);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-size: var(--text-sm);
}
.aliases-filters__chip { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); color: var(--ink); font-size: var(--text-sm); }
.aliases-filters__actions { display: flex; gap: var(--space-2); }
.aliases-page__status, .aliases-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.aliases-page__status { color: var(--ink-2); }
.aliases-page__error { color: var(--danger); flex-wrap: wrap; }
.aliases-page__note { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.aliases-page__edit-product { display: flex; flex-direction: column; gap: var(--space-1); min-width: 180px; }
.aliases-page__actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1); }
.aliases-page__confirm { font-size: var(--text-sm); color: var(--ink); }
.aliases-page__row-error { margin: 0; flex-basis: 100%; color: var(--danger); font-size: var(--text-sm); }
.aliases-page__row-result { margin: 0; flex-basis: 100%; color: var(--ink-2); font-size: var(--text-sm); }
.aliases-page__paging { display: flex; align-items: center; justify-content: flex-end; gap: var(--space-2); flex-wrap: wrap; font-size: var(--text-sm); color: var(--ink-2); }
</style>
