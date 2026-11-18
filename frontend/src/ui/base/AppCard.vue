<script setup lang="ts">
defineProps<{ title?: string }>()
</script>

<template>
  <section class="app-card">
    <header v-if="title || $slots.header" class="app-card__header">
      <slot name="header"><h3 class="app-card__title">{{ title }}</h3></slot>
      <slot name="actions" />
    </header>
    <div class="app-card__body"><slot /></div>
  </section>
</template>

<style scoped>
.app-card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  padding: var(--space-4);
}
.app-card__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}
.app-card__title { margin: 0; font-size: var(--text-lg); line-height: 24px; font-weight: 600; color: var(--ink); }
.app-card__body { color: var(--ink); }
</style>
