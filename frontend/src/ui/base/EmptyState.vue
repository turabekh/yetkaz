<script setup lang="ts">
import AppButton from './AppButton.vue'

withDefaults(defineProps<{ text: string; actionLabel?: string | undefined; icon?: string }>(), { actionLabel: undefined, icon: 'o_inbox' })
defineEmits<{ action: [] }>()
</script>

<template>
  <div class="empty-state">
    <q-icon :name="icon" size="40px" class="empty-state__icon" />
    <p class="empty-state__text">{{ text }}</p>
    <AppButton v-if="actionLabel" variant="secondary" :label="actionLabel" @click="$emit('action')" />
  </div>
</template>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-8) var(--space-4);
  text-align: center;
}
.empty-state__icon { color: var(--ink-2); }
.empty-state__text { margin: 0; font-size: var(--text-md); line-height: 22px; color: var(--ink-2); }
</style>
