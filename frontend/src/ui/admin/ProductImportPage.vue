<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { importTemplateUrl } from '../../core/api/productImport'
import { translateErrorCode } from '../../core/i18n/errors'
import { useProductImportStore } from '../../core/stores/productImport'
import AdminPageHeader from './AdminPageHeader.vue'
import AppButton from '../base/AppButton.vue'
import DataTable, { type DataColumn } from '../base/DataTable.vue'

const { t } = useI18n()
const router = useRouter()
const store = useProductImportStore()
store.reset()
const input = ref<HTMLInputElement | null>(null)

const columns = computed<DataColumn[]>(() => [
  { key: 'row', label: t('productImport.colRow'), numeric: true },
  { key: 'column', label: t('productImport.colColumn') },
  { key: 'code', label: t('productImport.colProblem') }
])
const errorRows = computed(() => (store.report?.errors ?? []).map((error, index) => ({ ...error, id: String(index) })))
const failure = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))
const showReport = computed(() => store.report !== null && store.phase !== 'imported')

function onFile(event: Event) {
  const target = event.target as HTMLInputElement
  store.select(target.files?.[0] ?? null)
}

function another() {
  store.reset()
  if (input.value) input.value.value = ''
}

onBeforeUnmount(() => store.reset())
</script>

<template>
  <q-page class="import-page">
    <AdminPageHeader :title="t('productImport.title')" :intro="t('productImport.intro')">
      <template #action>
        <a class="import-page__template" :href="importTemplateUrl" download data-test="import-template">
          <q-icon name="o_download" size="20px" />
          <span>{{ t('productImport.template') }}</span>
        </a>
      </template>
    </AdminPageHeader>

    <section v-if="store.phase === 'imported' && store.report" class="import-page__done" role="status" data-test="import-done">
      <h2 class="import-page__heading">
        <q-icon name="o_check_circle" size="24px" />
        <span>{{ t('productImport.done') }}</span>
      </h2>
      <ul class="import-page__counts" data-test="import-done-counts">
        <li>{{ t('productImport.rows', { count: store.report.rows }) }}</li>
        <li>{{ t('productImport.create', { count: store.report.create }) }}</li>
        <li>{{ t('productImport.update', { count: store.report.update }) }}</li>
        <li>{{ t('productImport.opening', { count: store.report.opening_lines }) }}</li>
        <li>{{ t('productImport.categories', { count: store.report.categories_created }) }}</li>
      </ul>
      <div class="import-page__actions">
        <AppButton icon="o_inventory_2" :label="t('productImport.toProducts')" data-test="import-to-products" @click="router.push({ name: 'admin-products' })" />
        <AppButton variant="secondary" :label="t('productImport.another')" data-test="import-another" @click="another" />
      </div>
    </section>

    <template v-else>
      <label class="import-page__file">
        <span>{{ t('productImport.file') }}</span>
        <input ref="input" type="file" accept=".csv,text/csv" :disabled="store.pending" data-test="import-file" @change="onFile">
        <span class="import-page__filename" data-test="import-filename">{{ store.file ? store.file.name : t('productImport.noFile') }}</span>
      </label>

      <div v-if="store.pending" class="import-page__status" data-test="import-pending">
        <q-spinner size="24px" />
        <span>{{ t(store.phase === 'importing' ? 'productImport.importing' : 'productImport.checking') }}</span>
      </div>

      <p v-if="failure" class="import-page__error" role="alert" data-test="import-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ failure }}</span>
      </p>

      <section v-if="showReport && store.report" class="import-page__report" data-test="import-report">
        <h2 class="import-page__heading">{{ t('productImport.summary') }}</h2>
        <ul class="import-page__counts" data-test="import-counts">
          <li>{{ t('productImport.rows', { count: store.report.rows }) }}</li>
          <li>{{ t('productImport.create', { count: store.report.create }) }}</li>
          <li>{{ t('productImport.update', { count: store.report.update }) }}</li>
          <li>{{ t('productImport.opening', { count: store.report.opening_lines }) }}</li>
          <li>{{ t('productImport.categories', { count: store.report.categories_created }) }}</li>
        </ul>
        <p v-if="errorRows.length === 0" class="import-page__clean" data-test="import-clean">
          <q-icon name="o_check_circle" size="20px" />
          <span>{{ t('productImport.clean') }}</span>
        </p>
        <template v-else>
          <p class="import-page__error" role="alert" data-test="import-errors-title">
            <q-icon name="o_error" size="20px" />
            <span>{{ t('productImport.errorsTitle', { count: errorRows.length }) }}</span>
          </p>
          <DataTable :columns="columns" :rows="errorRows">
            <template #cell-row="{ row }">{{ row.row }}</template>
            <template #cell-column="{ row }">{{ row.column ?? t('productImport.anyColumn') }}</template>
            <template #cell-code="{ row }"><span data-test="import-error-code">{{ translateErrorCode(t, row.code) }}</span></template>
          </DataTable>
        </template>
      </section>

      <div class="import-page__bar">
        <AppButton
          variant="secondary"
          icon="o_fact_check"
          :label="t('productImport.check')"
          :disabled="!store.file || store.pending"
          :loading="store.phase === 'checking'"
          data-test="import-check"
          @click="store.check()"
        />
        <AppButton
          icon="o_upload"
          :label="t('productImport.import')"
          :disabled="!store.canImport"
          :loading="store.phase === 'importing'"
          data-test="import-commit"
          @click="store.commit()"
        />
      </div>
    </template>
  </q-page>
</template>

<style scoped>
.import-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.import-page__template { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); color: var(--primary); font-weight: 600; text-decoration: none; }
.import-page__file { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.import-page__file input { min-height: var(--touch); }
.import-page__filename { color: var(--ink-2); }
.import-page__status, .import-page__error, .import-page__clean, .import-page__heading { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.import-page__status { color: var(--ink-2); }
.import-page__error { color: var(--danger); }
.import-page__clean { color: var(--primary); }
.import-page__heading { font-size: var(--text-lg); }
.import-page__report, .import-page__done { display: flex; flex-direction: column; gap: var(--space-3); }
.import-page__counts { margin: 0; padding-left: var(--space-4); display: flex; flex-direction: column; gap: var(--space-1); }
.import-page__actions, .import-page__bar { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.import-page__bar { justify-content: flex-end; }
</style>
