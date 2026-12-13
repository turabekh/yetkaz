<script setup lang="ts">
export type StatusTone = 'done' | 'info' | 'attention' | 'danger' | 'neutral'

withDefaults(defineProps<{ tone: StatusTone; icon: string; label: string; live?: boolean }>(), { live: false })
</script>

<template>
  <span class="status-pill" :class="`status-pill--${tone}`" :role="live ? 'status' : undefined">
    <q-icon :name="icon" size="16px" />
    <span>{{ label }}</span>
  </span>
</template>

<style scoped>
.status-pill {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  min-height: 28px;
  padding: 0 var(--space-3);
  border-radius: var(--radius-pill);
  font-size: var(--text-xs);
  line-height: 16px;
  font-weight: 600;
  width: fit-content;
  max-width: 100%;
}
.status-pill--neutral { background: var(--surface-2); color: var(--ink-2); }
.status-pill--done { background: var(--primary-tint); color: var(--primary); }
.status-pill--attention { background: var(--attention-tint); color: var(--attention); }
.status-pill--danger { background: var(--danger-tint); color: var(--danger); }
.status-pill--info { background: var(--info-tint); color: var(--info); }
</style>
