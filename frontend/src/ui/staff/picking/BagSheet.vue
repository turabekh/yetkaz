<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import QtyStepper from '../../base/QtyStepper.vue'
import { clampBags, maxBags, minBags } from '../../../core/domain/packing'

defineProps<{ pending: boolean }>()
const emit = defineEmits<{ submit: [bags: number]; cancel: [] }>()
const { t } = useI18n()
const bags = ref(minBags)
const root = ref<HTMLElement | null>(null)

function setBags(value: number) {
  bags.value = clampBags(value)
}
function focusables(): HTMLElement[] {
  return Array.from(root.value?.querySelectorAll<HTMLElement>('button:not([disabled]), [tabindex="0"]') ?? [])
}
function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('cancel')
    return
  }
  if (event.key !== 'Tab') return
  const items = focusables()
  const first = items[0]
  const last = items[items.length - 1]
  if (!first || !last) return
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}
onMounted(() => root.value?.querySelector<HTMLElement>('[data-test="bag-sheet-title"]')?.focus())
</script>

<template>
  <div ref="root" class="bags" role="dialog" aria-modal="true" aria-labelledby="bag-sheet-title" data-test="bag-sheet" @keydown="onKeydown">
    <h2 id="bag-sheet-title" class="bags__title" tabindex="-1" data-test="bag-sheet-title">{{ t('picking.pack.title') }}</h2>
    <div class="bags__stepper">
      <QtyStepper :model-value="bags" :unit-label="t('picking.pack.bagUnit')" :min="minBags" :max="maxBags" :group-label="t('picking.pack.bags')" :disabled="pending" :removable="false" data-test="bag-stepper" @update:model-value="setBags" />
    </div>
    <div class="bags__actions">
      <AppButton variant="secondary" size="lg" :label="t('picking.pack.cancel')" :disabled="pending" data-test="bag-cancel" @click="emit('cancel')" />
      <AppButton size="lg" block :loading="pending" :disabled="pending" :label="pending ? t('picking.pack.working') : t('picking.pack.submit')" data-test="bag-submit" @click="emit('submit', bags)" />
    </div>
  </div>
</template>

<style scoped>
.bags { position: fixed; left: 0; right: 0; bottom: 0; z-index: 10; display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4) var(--space-4) calc(var(--space-5) + env(safe-area-inset-bottom)); background: var(--surface); border-top: 1px solid var(--line); border-radius: var(--radius-lg) var(--radius-lg) 0 0; }
.bags__title { margin: 0; font-size: var(--text-lg); font-weight: 700; }
.bags__stepper { display: flex; justify-content: center; }
.bags__actions { display: flex; gap: var(--space-3); }
</style>
