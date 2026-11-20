<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import OrderPage from '../../admin/orders/OrderPage.vue'
import AppButton from '../../base/AppButton.vue'

const props = defineProps<{ orderId: string; title: string; focusTarget: (previous: HTMLElement | null) => HTMLElement | null }>()
const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const panel = ref<HTMLElement | null>(null)
let returnFocus: HTMLElement | null = null
const fieldTags = ['INPUT', 'TEXTAREA', 'SELECT']
const focusable = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

function items(): HTMLElement[] {
  return panel.value ? Array.from(panel.value.querySelectorAll<HTMLElement>(focusable)) : []
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    const target = event.target
    if (target instanceof HTMLElement && (fieldTags.includes(target.tagName) || target.isContentEditable)) return
    event.preventDefault()
    const dismiss = panel.value ? Array.from(panel.value.querySelectorAll<HTMLButtonElement>('[data-panel-dismiss]')) : []
    const inner = dismiss[dismiss.length - 1]
    if (inner) {
      if (!inner.disabled) inner.click()
      return
    }
    emit('close')
    return
  }
  if (event.key !== 'Tab') return
  const list = items()
  const first = list[0]
  const last = list[list.length - 1]
  if (!first || !last) return
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first.focus()
  }
}

onMounted(async () => {
  document.body.classList.add('ops-scroll-lock')
  returnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  await nextTick()
  panel.value?.focus()
})

onBeforeUnmount(() => {
  document.body.classList.remove('ops-scroll-lock')
  props.focusTarget(returnFocus)?.focus()
})
</script>

<template>
  <div class="ops-drawer" data-test="ops-drawer-backdrop" @click.self="emit('close')">
    <section ref="panel" class="ops-drawer__panel" role="dialog" aria-modal="true" :aria-label="title" tabindex="-1" data-test="ops-drawer" @keydown="onKeydown">
      <header class="ops-drawer__head">
        <h2 class="ops-drawer__title">{{ title }}</h2>
        <AppButton variant="quiet" type="button" icon="o_close" icon-only :label="t('operations.close')" data-test="ops-drawer-close" @click="emit('close')" />
      </header>
      <OrderPage :order-id="orderId" />
    </section>
  </div>
</template>

<style scoped>
.ops-drawer { position: fixed; inset: 0; z-index: 3000; background: color-mix(in srgb, var(--ink) 40%, transparent); display: flex; justify-content: flex-end; }
.ops-drawer__panel { width: min(100%, 560px); height: 100%; overflow-y: auto; background: var(--surface-2); padding: var(--space-3); display: flex; flex-direction: column; gap: var(--space-3); }
.ops-drawer__panel:focus-visible { outline: 2px solid var(--primary); }
.ops-drawer__head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.ops-drawer__title { font-size: var(--text-lg); margin: 0; }
</style>

<style>
body.ops-scroll-lock { overflow: hidden; }
</style>
