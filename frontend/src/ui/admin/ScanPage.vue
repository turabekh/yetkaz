<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { translateErrorCode } from '../../core/i18n/errors'
import { useScanStore } from '../../core/stores/scan'
import AdminPageHeader from './AdminPageHeader.vue'
import AppButton from '../base/AppButton.vue'
import AppCard from '../base/AppCard.vue'
import BarcodeScanner from '../base/BarcodeScanner.vue'
import MoneyText from '../base/MoneyText.vue'
import StatusPill from '../base/StatusPill.vue'

const searchDelayMs = 300

const { t } = useI18n()
const router = useRouter()
const scan = useScanStore()
const attachOpen = ref(false)
const searchText = ref('')
let searchTimer: ReturnType<typeof setTimeout> | null = null

const lookupError = computed(() => (scan.errorCode ? translateErrorCode(t, scan.errorCode) : ''))
const attachError = computed(() => (scan.attachErrorCode ? translateErrorCode(t, scan.attachErrorCode) : ''))

function onScanned(code: string) {
  attachOpen.value = false
  searchText.value = ''
  void scan.lookup(code)
}

function onSearch() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => void scan.search(searchText.value), searchDelayMs)
}

function openProduct() {
  if (scan.product) void router.push({ name: 'admin-product-edit', params: { id: scan.product.id } })
}

function createProduct() {
  void router.push({ name: 'admin-product-new', query: { barcode: scan.code } })
}

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer)
  scan.clear()
})
</script>

<template>
  <q-page class="scan-page">
    <AdminPageHeader :title="t('scanPage.title')" />
    <BarcodeScanner @scanned="onScanned" />

    <p v-if="scan.state === 'looking'" class="scan-page__status" role="status" data-test="scan-looking">
      <q-spinner size="20px" />
      <span>{{ t('scanPage.looking', { code: scan.code }) }}</span>
    </p>

    <p v-else-if="scan.state === 'error'" class="scan-page__error" role="alert" data-test="scan-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ lookupError }}</span>
      <AppButton variant="secondary" :label="t('scanPage.retry')" data-test="scan-retry" @click="scan.retry()" />
    </p>

    <AppCard v-else-if="scan.state === 'known' && scan.product" :title="t('scanPage.found')" data-test="scan-known">
      <div class="scan-page__product">
        <strong data-test="scan-product-name">{{ scan.product.name_uz }}</strong>
        <span class="scan-page__muted">{{ scan.product.name_ru }}</span>
        <MoneyText :amount="scan.product.price" />
        <span class="scan-page__muted" data-test="scan-code">{{ t('scanPage.code', { code: scan.code }) }}</span>
        <StatusPill
          :tone="scan.product.active ? 'done' : 'neutral'"
          :icon="scan.product.active ? 'o_check_circle' : 'o_block'"
          :label="scan.product.active ? t('scanPage.active') : t('scanPage.inactive')"
        />
      </div>
      <p v-if="scan.attached" class="scan-page__ok" role="status" data-test="scan-attached">{{ t('scanPage.attached') }}</p>
      <AppButton icon="o_open_in_new" size="lg" block :label="t('scanPage.open')" data-test="scan-open" @click="openProduct" />
    </AppCard>

    <AppCard v-else-if="scan.state === 'unknown'" data-test="scan-unknown">
      <p class="scan-page__unknown">
        <q-icon name="o_help_outline" size="20px" />
        <span data-test="scan-unknown-text">{{ t('scanPage.unknown', { code: scan.code }) }}</span>
      </p>
      <div class="scan-page__actions">
        <AppButton variant="secondary" icon="o_link" block :label="t('scanPage.attachTitle')" data-test="scan-attach-open" @click="attachOpen = true" />
        <AppButton icon="o_add" block :label="t('scanPage.create')" data-test="scan-create" @click="createProduct" />
      </div>
      <div v-if="attachOpen" class="scan-page__attach" data-test="scan-attach">
        <label class="scan-page__field">
          <span>{{ t('scanPage.searchLabel') }}</span>
          <input v-model="searchText" type="search" autocomplete="off" data-test="scan-search" @input="onSearch">
        </label>
        <p v-if="scan.searchState === 'loading'" class="scan-page__status" data-test="scan-search-loading">
          <q-spinner size="20px" />
          <span>{{ t('base.loading') }}</span>
        </p>
        <p v-else-if="scan.searchState === 'error'" class="scan-page__error" role="alert" data-test="scan-search-error">
          <q-icon name="o_error" size="20px" />
          <span>{{ t('scanPage.searchError') }}</span>
        </p>
        <p v-else-if="scan.searchState === 'ready' && scan.searchItems.length === 0" class="scan-page__muted" data-test="scan-search-empty">
          {{ t('scanPage.searchEmpty') }}
        </p>
        <ul v-else-if="scan.searchState === 'ready'" class="scan-page__results">
          <li v-for="item in scan.searchItems" :key="item.id" class="scan-page__result" data-test="scan-result">
            <span class="scan-page__result-name">
              <strong>{{ item.name_uz }}</strong>
              <span class="scan-page__muted">{{ item.name_ru }}</span>
            </span>
            <AppButton
              variant="secondary"
              :label="t('scanPage.attachOne')"
              :aria-label="t('scanPage.attachTo', { name: item.name_uz })"
              :loading="scan.attachingId === item.id"
              :disabled="scan.attachingId !== null"
              data-test="scan-attach-one"
              @click="scan.attach(item.id)"
            />
          </li>
        </ul>
        <p v-if="attachError" class="scan-page__error" role="alert" data-test="scan-attach-error">
          <q-icon name="o_error" size="20px" />
          <span>{{ attachError }}</span>
        </p>
      </div>
    </AppCard>
  </q-page>
</template>

<style scoped>
.scan-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); max-width: 560px; }
.scan-page__status, .scan-page__error, .scan-page__unknown { display: flex; align-items: center; gap: var(--space-2); margin: 0; flex-wrap: wrap; }
.scan-page__status { color: var(--ink-2); }
.scan-page__error { color: var(--danger); }
.scan-page__ok { margin: 0; color: var(--primary); font-size: var(--text-sm); }
.scan-page__muted { color: var(--ink-2); font-size: var(--text-sm); margin: 0; }
.scan-page__product { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-1); margin-bottom: var(--space-3); }
.scan-page__actions, .scan-page__attach { display: flex; flex-direction: column; gap: var(--space-2); margin-top: var(--space-3); }
.scan-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.scan-page__field input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.scan-page__results { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.scan-page__result { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); min-height: 56px; border-bottom: 1px solid var(--line); }
.scan-page__result-name { display: flex; flex-direction: column; }
</style>
