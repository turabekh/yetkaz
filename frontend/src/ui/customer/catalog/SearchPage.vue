<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import ProductCard from '../../base/ProductCard.vue'
import CartControl from '../cart/CartControl.vue'
import { useCustomerSearchStore } from '../../../core/stores/customerSearch'
import { errorKey } from '../../../core/i18n/errors'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const search = useCustomerSearchStore()
const input = ref<HTMLInputElement | null>(null)
const text = ref(routeQuery())
const knownError = computed(() => (search.errorCode ? errorKey(search.errorCode) !== 'errors.unknown' : false))
const errorText = computed(() => (search.errorCode && knownError.value ? t(errorKey(search.errorCode)) : t('catalog.loadError')))

function routeQuery(): string {
  return typeof route.query.q === 'string' ? route.query.q : ''
}

const announcement = computed(() => {
  if (search.state !== 'ready') return ''
  if (search.items.length === 0) return t('catalog.searchEmpty', { q: search.settled.trim() })
  return t('catalog.searchFound', { n: search.items.length })
})

let ownWrites = 0

function syncUrl(value: string) {
  if (value.trim() === routeQuery().trim()) return
  const query = value.trim() ? { q: value } : {}
  ownWrites++
  void router.replace({ name: 'customer-search', query }).finally(() => { ownWrites-- })
}

function onInput(event: Event) {
  text.value = (event.target as HTMLInputElement).value
  search.schedule(text.value)
}

function submit() {
  void search.searchNow(text.value, true)
  input.value?.blur()
}

function pickRecent(value: string) {
  text.value = value
  void search.searchNow(value, true)
}

function retry() {
  void search.searchNow(text.value)
}

watch(() => search.settled, (value) => {
  if (route.name === 'customer-search') syncUrl(value)
})

watch(() => route.query.q, () => {
  if (route.name !== 'customer-search') return
  const next = routeQuery()
  if (ownWrites > 0 || next === text.value) return
  text.value = next
  void search.searchNow(next)
}, { flush: 'sync' })

onMounted(() => {
  void search.searchNow(text.value)
  input.value?.focus()
})

onBeforeUnmount(() => {
  search.rememberShown()
  search.cancel()
})
</script>

<template>
  <q-page class="search">
    <form class="search__form" role="search" data-test="search-page-form" @submit.prevent="submit">
      <q-icon name="o_search" size="20px" class="search__icon" />
      <input
        ref="input"
        :value="text"
        type="search"
        enterkeyhint="search"
        autocomplete="off"
        class="search__input"
        :aria-label="t('catalog.search')"
        :placeholder="t('catalog.searchPlaceholder')"
        data-test="search-page-input"
        @input="onInput"
      >
    </form>
    <p class="search__live" role="status" aria-live="polite" data-test="search-announce">{{ announcement }}</p>

    <section v-if="!text.trim()" class="search__recent" data-test="search-idle">
      <template v-if="search.recent.length">
        <div class="search__recent-head">
          <h2 class="search__title">{{ t('catalog.recentSearches') }}</h2>
          <button type="button" class="search__clear" data-test="recent-clear" :aria-label="t('catalog.clearRecentLabel')" @click="search.clearRecent()">{{ t('catalog.clearRecent') }}</button>
        </div>
        <ul class="search__chips" data-test="recent-searches">
          <li v-for="item in search.recent" :key="item">
            <button type="button" class="search__chip" data-test="recent-chip" @click="pickRecent(item)">
              <q-icon name="o_history" size="18px" />
              <span>{{ item }}</span>
            </button>
          </li>
        </ul>
      </template>
      <EmptyState v-else icon="o_search" :text="t('catalog.searchStart')" data-test="search-start" />
    </section>
    <p v-else-if="search.state === 'short'" class="search__note" data-test="search-short">{{ t('catalog.searchShort') }}</p>
    <p v-else-if="search.state === 'loading' || search.state === 'idle'" class="search__note" data-test="search-loading">
      <q-spinner size="20px" />
      <span>{{ t('catalog.loading') }}</span>
    </p>
    <div v-else-if="search.state === 'error'" class="search__error" role="alert" data-test="search-error">
      <EmptyState icon="o_error_outline" :text="errorText" />
      <AppButton v-if="!knownError" variant="secondary" :label="t('catalog.retry')" data-test="search-retry" @click="retry" />
    </div>
    <div v-else-if="search.items.length === 0" class="search__empty" data-test="search-empty">
      <EmptyState icon="o_search_off" :text="t('catalog.searchEmpty', { q: text.trim() })" />
      <p class="search__hint" data-test="search-empty-hint">{{ t('catalog.searchEmptyHint') }}</p>
    </div>
    <section v-else class="search__results">
      <p class="search__count" data-test="search-count">{{ t('catalog.searchCount', { n: search.items.length }, search.items.length) }}</p>
      <ul class="search__grid" data-test="search-results" @click="search.rememberShown()">
        <li v-for="product in search.items" :key="product.id">
          <ProductCard :product="product" :to="`/p/${product.id}`"><template #action><CartControl :product="product" compact /></template></ProductCard>
        </li>
      </ul>
    </section>
  </q-page>
</template>

<style scoped>
.search { display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-4); padding-bottom: var(--space-6); }
.search__form { position: relative; }
.search__live { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.search__icon { position: absolute; left: var(--space-3); top: 14px; color: var(--ink-2); }
.search__input { width: 100%; height: var(--touch); box-sizing: border-box; padding: 0 var(--space-3) 0 44px; border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-md); }
.search__input:focus-visible { outline: 2px solid var(--primary); }
.search__recent { display: flex; flex-direction: column; gap: var(--space-3); }
.search__recent-head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); }
.search__title { margin: 0; font-size: var(--text-lg); font-weight: 700; line-height: 24px; }
.search__clear { min-height: var(--touch); padding: 0 var(--space-3); border: 0; background: transparent; color: var(--primary); font: inherit; font-weight: 700; }
.search__clear:focus-visible, .search__chip:focus-visible { outline: 2px solid var(--primary); }
.search__chips { display: flex; flex-wrap: wrap; gap: var(--space-2); margin: 0; padding: 0; list-style: none; }
.search__chip { display: inline-flex; align-items: center; gap: var(--space-1); min-height: var(--touch); padding: 0 var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); font: inherit; font-weight: 600; }
.search__note { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--ink-2); }
.search__error, .search__empty { display: flex; flex-direction: column; align-items: center; gap: var(--space-3); }
.search__hint { margin: 0; color: var(--ink-2); text-align: center; }
.search__results { display: flex; flex-direction: column; gap: var(--space-2); }
.search__count { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.search__grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-3); margin: 0; padding: 0; list-style: none; }
</style>
