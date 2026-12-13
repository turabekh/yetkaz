<script setup lang="ts">
defineProps<{ title: string; intro?: string | undefined }>()
</script>

<template>
  <header class="page-header" data-test="page-header">
    <div class="page-header__text">
      <h1 class="page-header__title" data-test="page-title">{{ title }}</h1>
      <p v-if="intro" class="page-header__intro">{{ intro }}</p>
    </div>
    <div v-if="$slots.action" class="page-header__action" data-test="page-action">
      <slot name="action" />
    </div>
  </header>
</template>

<style scoped>
.page-header { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: var(--space-3); }
.page-header__text { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; }
.page-header__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.page-header__intro { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.page-header__action { display: flex; gap: var(--space-2); flex-wrap: wrap; }
@media (max-width: 599px) {
  .page-header { gap: var(--space-2); }
  .page-header__title { font-size: var(--text-xl); }
  .page-header__action { width: 100%; }
  .page-header__action > :deep(*) { flex: 1 1 auto; }
  .page-header__action > :deep(.status-pill) { flex: none; }
}
</style>
