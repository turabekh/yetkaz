<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { entryToQty, isOverweight, overweightPercent, padKeys, pressPad, weighedLineTotal, type PadKey } from '../../../core/domain/weighing'
import { formatQty } from '../../../core/domain/quantity'
import type { PickLine } from '../../../core/api/picking'

const props = withDefaults(defineProps<{ line: PickLine; name: string; overweightPct?: number | null }>(), { overweightPct: null })
const emit = defineEmits<{ submit: [qty: string]; cancel: [] }>()
const { t } = useI18n()
const entry = ref('')
const confirming = ref(false)
const root = ref<HTMLElement | null>(null)
const display = ref<HTMLElement | null>(null)
const qty = computed(() => entryToQty(entry.value))
const total = computed(() => (props.line.unit_price === undefined ? null : weighedLineTotal(qty.value, props.line.unit_price)))
const unitLabel = computed(() => t(`cart.units.${props.line.unit}`))
const overPct = computed(() => (qty.value ? overweightPercent(qty.value, props.line.requested_qty) : 0))

function press(key: PadKey) {
  entry.value = pressPad(entry.value, key)
}
function submit() {
  if (!qty.value) return
  if (!confirming.value && props.overweightPct !== null && isOverweight(qty.value, props.line.requested_qty, props.overweightPct)) {
    confirming.value = true
    void nextTick(() => root.value?.querySelector<HTMLElement>('[data-test="weigh-confirm-ask"]')?.focus())
    return
  }
  emit('submit', qty.value)
}
function back() {
  confirming.value = false
  void nextTick(() => display.value?.focus())
}
function keyLabel(key: PadKey) {
  return key === 'back' ? t('picking.weigh.back') : key === ',' ? t('picking.weigh.comma') : key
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
onMounted(() => display.value?.focus())
</script>

<template>
  <div ref="root" class="pad" role="dialog" aria-modal="true" :aria-label="t('picking.weigh.title')" data-test="weigh-pad" @keydown="onKeydown">
    <h2 class="pad__name">{{ name }}</h2>
    <span class="pad__requested" data-test="weigh-requested">{{ t('picking.weigh.requested', { qty: formatQty(line.requested_qty, unitLabel) }) }}</span>
    <div ref="display" class="pad__display" tabindex="0" aria-live="polite" data-test="weigh-display">
      <span class="pad__entry" data-test="weigh-entry">{{ entry || '0' }}</span>
      <span class="pad__unit" data-test="weigh-unit">{{ unitLabel }}</span>
    </div>
    <div v-if="total !== null" class="pad__total" data-test="weigh-total"><span>{{ t('picking.weigh.total') }}</span><MoneyText :amount="total" size="md" /></div>
    <template v-if="confirming">
      <p class="pad__confirm" role="alert" data-test="weigh-confirm">{{ t('picking.weigh.confirmOver', { pct: overPct }) }}</p>
      <div class="pad__actions">
        <AppButton variant="secondary" size="lg" :label="t('picking.weigh.confirmBack')" data-test="weigh-confirm-back" @click="back" />
        <AppButton size="lg" block :label="t('picking.weigh.confirmAsk')" data-test="weigh-confirm-ask" @click="submit" />
      </div>
    </template>
    <template v-else>
      <span class="pad__hint">{{ t('picking.weigh.overHint') }}</span>
      <div class="pad__keys">
        <button v-for="key in padKeys" :key="key" type="button" class="pad__key" :aria-label="keyLabel(key)" :data-test="`weigh-key-${key}`" @click="press(key)">
          <q-icon v-if="key === 'back'" name="backspace" size="26px" />
          <template v-else>{{ key }}</template>
        </button>
      </div>
      <div class="pad__actions">
        <AppButton variant="secondary" size="lg" :label="t('picking.weigh.cancel')" data-test="weigh-cancel" @click="emit('cancel')" />
        <AppButton size="lg" block :disabled="!qty" :label="t('picking.weigh.submit')" data-test="weigh-submit" @click="submit" />
      </div>
    </template>
  </div>
</template>

<style scoped>
.pad { position: fixed; left: 0; right: 0; bottom: 0; z-index: 10; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-4) var(--space-4) calc(var(--space-5) + env(safe-area-inset-bottom)); background: var(--surface); border-top: 1px solid var(--line); border-radius: var(--radius-lg) var(--radius-lg) 0 0; }
.pad__name { margin: 0; font-size: var(--text-lg); font-weight: 700; }
.pad__requested { font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); }
.pad__display { display: flex; align-items: baseline; justify-content: flex-end; gap: var(--space-2); padding: var(--space-2) var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); }
.pad__entry { font-size: var(--text-2xl); font-weight: 800; font-variant-numeric: tabular-nums; }
.pad__unit { font-size: var(--text-lg); font-weight: 700; color: var(--ink-2); }
.pad__total { display: flex; justify-content: space-between; align-items: center; font-weight: 600; }
.pad__hint { font-size: var(--text-sm); color: var(--ink-2); }
.pad__confirm { margin: 0; padding: var(--space-3); border-radius: var(--radius-md); background: var(--attention-tint); font-size: var(--text-lg); font-weight: 700; }
.pad__keys { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--space-2); }
.pad__key { min-height: var(--touch-lg); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); font: inherit; font-size: var(--text-xl); font-weight: 700; display: flex; align-items: center; justify-content: center; }
.pad__actions { display: flex; gap: var(--space-3); }
</style>
