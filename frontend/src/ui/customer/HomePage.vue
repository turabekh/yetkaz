<script setup lang="ts">
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
</script>

<template>
  <q-page class="placeholder-page">
    <h1 class="placeholder-page__title">{{ t('customer.title') }}</h1>
    <p class="placeholder-page__text">{{ t('customer.placeholder') }}</p>
  </q-page>
</template>

<style scoped>
.placeholder-page { padding: var(--space-4); }
.placeholder-page__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0 0 var(--space-2); }
.placeholder-page__text { color: var(--ink-2); margin: 0 0 var(--space-4); }
</style>
