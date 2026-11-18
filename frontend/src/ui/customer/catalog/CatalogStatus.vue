<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import EmptyState from '../../base/EmptyState.vue'
import { isNotFoundCode, type CatalogLoadState } from '../../../core/stores/catalog'

const props = withDefaults(defineProps<{ state: CatalogLoadState; empty: boolean; emptyText: string; errorCode?: string | null }>(), { errorCode: null })
const emit = defineEmits<{ retry: [] }>()
const { t } = useI18n()
const notFound = computed(() => props.state === 'error' && isNotFoundCode(props.errorCode))
</script>

<template>
  <p v-if="state === 'loading' || state === 'idle'" class="catalog-status" role="status" data-test="catalog-loading">
    <q-spinner size="20px" />
    <span>{{ t('catalog.loading') }}</span>
  </p>
  <div v-else-if="notFound" class="catalog-status__not-found" data-test="catalog-not-found">
    <EmptyState icon="o_search_off" :text="t('catalog.notFound')" />
    <router-link to="/" class="catalog-status__home" data-test="catalog-home-link">{{ t('catalog.goHome') }}</router-link>
  </div>
  <EmptyState v-else-if="state === 'error'" icon="o_error_outline" :text="t('catalog.loadError')" :action-label="t('catalog.retry')" data-test="catalog-error" @action="emit('retry')" />
  <EmptyState v-else-if="empty" icon="o_inventory_2" :text="emptyText" data-test="catalog-empty" />
  <slot v-else />
</template>

<style scoped>
.catalog-status { display: flex; align-items: center; gap: var(--space-2); margin: 0; padding: var(--space-4) 0; color: var(--ink-2); }
.catalog-status__not-found { display: flex; flex-direction: column; align-items: center; gap: var(--space-3); }
.catalog-status__home { display: inline-flex; align-items: center; min-height: var(--touch); padding: 0 var(--space-4); color: var(--primary); font-weight: 700; }
.catalog-status__home:focus-visible { outline: 2px solid var(--primary); }
</style>
