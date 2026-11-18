<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { formatAuditTime } from '../../../core/domain/audit'
import { categoryOptions } from '../../../core/domain/categoryTree'
import type { Stocktake, StocktakeScope } from '../../../core/api/stocktakes'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useCategoriesStore } from '../../../core/stores/categories'
import { useStocktakesStore } from '../../../core/stores/stocktake'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import StocktakeStatusPill from './StocktakeStatusPill.vue'

const { t, locale } = useI18n()
const router = useRouter()
const store = useStocktakesStore()
const categories = useCategoriesStore()
const scope = ref<StocktakeScope>('all')
const categoryId = ref('')

const options = computed(() => categoryOptions(categories.items))
const errorText = computed(() => (store.errorCode ? translateErrorCode(t, store.errorCode) : ''))

function scopeLabel(item: Stocktake): string {
  if (item.scope === 'all') return t('stocktakesAdmin.scopeAllLabel')
  const name = item.category_name ?? categories.items.find((category) => category.id === item.category_id)?.name_uz ?? ''
  return t('stocktakesAdmin.scopeCategoryLabel', { name })
}

async function start() {
  const id = await store.start({ scope: scope.value, category_id: scope.value === 'category' ? categoryId.value || null : null })
  if (id) await router.push({ name: 'admin-stocktake', params: { id } })
}

function open(id: string) {
  void router.push({ name: 'admin-stocktake', params: { id } })
}

onMounted(() => {
  void store.load()
  void categories.load()
})
</script>

<template>
  <q-page class="stocktakes-page">
    <AdminPageHeader :title="t('stocktakesAdmin.title')" />
    <p class="stocktakes-page__muted">{{ t('stocktakesAdmin.intro') }}</p>

    <section class="stocktakes-page__start" data-test="stocktake-start-panel">
      <h2 class="stocktakes-page__h">{{ t('stocktakesAdmin.startTitle') }}</h2>
      <label class="stocktakes-page__radio">
        <input v-model="scope" type="radio" value="all" data-test="stocktake-scope-all">
        <span>{{ t('stocktakesAdmin.scopeAll') }}</span>
      </label>
      <label class="stocktakes-page__radio">
        <input v-model="scope" type="radio" value="category" data-test="stocktake-scope-category">
        <span>{{ t('stocktakesAdmin.scopeCategory') }}</span>
      </label>
      <label v-if="scope === 'category'" class="stocktakes-page__field">
        <span>{{ t('stocktakesAdmin.category') }}</span>
        <select v-model="categoryId" data-test="stocktake-category">
          <option value="">{{ t('stocktakesAdmin.chooseCategory') }}</option>
          <option v-for="option in options" :key="option.id" :value="option.id">{{ option.label }}</option>
        </select>
      </label>
      <p v-if="errorText" class="stocktakes-page__error" role="alert" data-test="stocktake-start-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ errorText }}</span>
      </p>
      <AppButton size="lg" block icon="o_play_arrow" :label="t('stocktakesAdmin.start')" :loading="store.starting" :disabled="store.starting || (scope === 'category' && !categoryId)" data-test="stocktake-start" @click="start" />
    </section>

    <p v-if="store.state === 'loading'" class="stocktakes-page__muted" data-test="stocktakes-loading">
      <q-spinner size="20px" />
      <span>{{ t('stocktakesAdmin.loading') }}</span>
    </p>
    <div v-else-if="store.state === 'error'" class="stocktakes-page__error" role="alert" data-test="stocktakes-error">
      <span>{{ t('stocktakesAdmin.loadError') }}</span>
      <AppButton variant="secondary" :label="t('stocktakesAdmin.retry')" @click="store.load()" />
    </div>
    <EmptyState v-else-if="store.state === 'ready' && store.items.length === 0" :text="t('stocktakesAdmin.empty')" data-test="stocktakes-empty" />
    <ul v-else class="stocktakes-page__list">
      <li v-for="item in store.items" :key="item.id" class="stocktakes-page__row" data-test="stocktake-row">
        <div class="stocktakes-page__row-main">
          <strong data-test="stocktake-number">{{ t('stocktakesAdmin.number', { number: item.number }) }}</strong>
          <span data-test="stocktake-scope">{{ scopeLabel(item) }}</span>
          <span data-test="stocktake-progress">{{ t('stocktakesAdmin.progress', { counted: item.counted_lines, total: item.total_lines }) }}</span>
          <span class="stocktakes-page__muted">{{ t('stocktakesAdmin.started', { time: formatAuditTime(item.started_at, locale) }) }}</span>
          <StocktakeStatusPill :status="item.status" />
        </div>
        <AppButton variant="secondary" :label="t('stocktakesAdmin.open')" data-test="stocktake-open" @click="open(item.id)" />
      </li>
    </ul>
    <p v-if="store.moreFailed" class="stocktakes-page__error" role="alert" data-test="stocktakes-more-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('stocktakesAdmin.loadMoreError') }}</span>
    </p>
    <AppButton v-if="store.state === 'ready' && store.nextCursor !== null" variant="secondary" block :label="store.loadingMore ? t('stocktakesAdmin.loadingMore') : t('stocktakesAdmin.loadMore')" :loading="store.loadingMore" :disabled="store.loadingMore" data-test="stocktakes-more" @click="store.loadMore()" />
  </q-page>
</template>

<style scoped>
.stocktakes-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-3); max-width: 720px; }
.stocktakes-page__h { margin: 0; font-size: var(--text-md); }
.stocktakes-page__start { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.stocktakes-page__radio { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); }
.stocktakes-page__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.stocktakes-page__field select { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; }
.stocktakes-page__muted, .stocktakes-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; flex-wrap: wrap; }
.stocktakes-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.stocktakes-page__error { color: var(--danger); }
.stocktakes-page__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.stocktakes-page__row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); min-height: 56px; padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.stocktakes-page__row-main { display: flex; flex-direction: column; gap: var(--space-1); }
</style>
