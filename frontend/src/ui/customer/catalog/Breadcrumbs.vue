<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import type { Crumb } from '../../../core/api/catalog'
import { localName } from '../../../core/domain/catalog'

defineProps<{ crumbs: Crumb[]; currentId?: string | undefined }>()
const { t, locale } = useI18n()
</script>

<template>
  <nav class="crumbs" :aria-label="t('catalog.breadcrumbs')" data-test="breadcrumbs">
    <router-link to="/" class="crumbs__link">{{ t('catalog.home') }}</router-link>
    <template v-for="crumb in crumbs" :key="crumb.id">
      <q-icon name="o_chevron_right" size="16px" class="crumbs__sep" />
      <span v-if="crumb.id === currentId" class="crumbs__current" aria-current="page">{{ localName(crumb, locale) }}</span>
      <router-link v-else :to="`/c/${crumb.id}`" class="crumbs__link">{{ localName(crumb, locale) }}</router-link>
    </template>
  </nav>
</template>

<style scoped>
.crumbs { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-1); font-size: var(--text-sm); color: var(--ink-2); }
.crumbs__link { display: inline-flex; align-items: center; min-height: var(--touch); color: var(--primary); font-weight: 600; text-decoration: none; }
.crumbs__current { font-weight: 600; color: var(--ink); }
</style>
