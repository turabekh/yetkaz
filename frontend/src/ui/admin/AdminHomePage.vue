<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import HealthBadge from './HealthBadge.vue'
import StockAlertsWidget from './StockAlertsWidget.vue'

const { t } = useI18n()
</script>

<template>
  <q-page class="placeholder-page">
    <h1 class="placeholder-page__title">{{ t('admin.title') }}</h1>
    <p class="placeholder-page__text">{{ t('admin.placeholder') }}</p>
    <StockAlertsWidget />
    <HealthBadge />
  </q-page>
</template>

<style scoped>
.placeholder-page { padding: var(--space-4); }
.placeholder-page__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0 0 var(--space-2); }
.placeholder-page__text { color: var(--ink-2); margin: 0 0 var(--space-4); }
</style>
