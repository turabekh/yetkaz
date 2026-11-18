<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import EmptyState from '../../base/EmptyState.vue'

const { t } = useI18n()
const route = useRoute()
const q = computed(() => (typeof route.query.q === 'string' ? route.query.q.trim() : ''))
</script>

<template>
  <q-page class="search">
    <EmptyState icon="o_search" :text="q ? t('catalog.searchFor', { q }) : t('catalog.searchSoon')" data-test="search-soon" />
  </q-page>
</template>

<style scoped>
.search { padding: var(--space-4); }
</style>
