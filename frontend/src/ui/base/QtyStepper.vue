<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatQty, isAtMax, isAtMin, milliToText, stepDown, stepUp, toMilli, typedQty, type StepRange } from '../../core/domain/quantity'

const props = withDefaults(
  defineProps<{ modelValue: number; unitLabel: string; step?: number; min?: number | undefined; max?: number | undefined; disabled?: boolean; groupLabel?: string | undefined; compact?: boolean; removable?: boolean }>(),
  { step: 1, min: undefined, max: undefined, disabled: false, groupLabel: undefined, compact: false, removable: true }
)
const emit = defineEmits<{ 'update:modelValue': [value: number]; remove: [] }>()
const { t } = useI18n()

const REPEAT_DELAY_MS = 450
const REPEAT_EVERY_MS = 120

const range = computed((): StepRange => ({ step: props.step, min: props.min ?? props.step, max: props.max }))
const atMin = computed(() => isAtMin(props.modelValue, range.value))
const atMax = computed(() => isAtMax(props.modelValue, range.value))
const label = computed(() => formatQty(props.modelValue, props.unitLabel))
const showRemove = computed(() => props.removable && atMin.value)
const editing = ref(false)
const typed = ref('')
const field = ref<HTMLInputElement | null>(null)

async function startTyping() {
  if (props.disabled) return
  stopRepeat()
  typed.value = milliToText(toMilli(props.modelValue)).replace('.', ',')
  editing.value = true
  await nextTick()
  field.value?.focus()
  field.value?.select()
}

function finishTyping() {
  if (!editing.value) return
  editing.value = false
  const qty = typedQty(typed.value, range.value)
  if (qty === null) return
  if (qty === 0) {
    if (props.removable) emit('remove')
    return
  }
  if (toMilli(qty) !== toMilli(props.modelValue)) emit('update:modelValue', qty)
}

let current = 0
let delayTimer: ReturnType<typeof setTimeout> | undefined
let repeatTimer: ReturnType<typeof setInterval> | undefined
let repeated = false
let pressed = false

function apply(direction: 1 | -1): boolean {
  if (direction === 1) {
    if (isAtMax(current, range.value)) return false
    current = stepUp(current, range.value)
    emit('update:modelValue', current)
    return true
  }
  if (isAtMin(current, range.value)) {
    if (props.removable) emit('remove')
    return false
  }
  current = stepDown(current, range.value)
  emit('update:modelValue', current)
  return true
}

function stopRepeat() {
  clearTimeout(delayTimer)
  clearInterval(repeatTimer)
  delayTimer = undefined
  repeatTimer = undefined
}

function releaseHold() {
  pressed = false
  stopRepeat()
}

function abandonHold() {
  stopRepeat()
  if (!pressed) return
  pressed = false
  repeated = false
}

function cancelHold() {
  pressed = false
  stopRepeat()
  repeated = false
}

function startRepeat(direction: 1 | -1) {
  if (props.disabled) return
  stopRepeat()
  repeated = false
  pressed = true
  current = props.modelValue
  if (direction === -1 && atMin.value) return
  delayTimer = setTimeout(() => {
    repeated = true
    if (!apply(direction)) return
    repeatTimer = setInterval(() => {
      if (direction === -1 && isAtMin(current, range.value)) return stopRepeat()
      if (!apply(direction)) stopRepeat()
    }, REPEAT_EVERY_MS)
  }, REPEAT_DELAY_MS)
}

function onClick(direction: 1 | -1) {
  stopRepeat()
  if (repeated) {
    repeated = false
    return
  }
  current = props.modelValue
  apply(direction)
}

onBeforeUnmount(stopRepeat)
</script>

<template>
  <div class="qty-stepper" :class="{ 'qty-stepper--compact': compact }" role="group" :aria-label="groupLabel ?? t('base.qty.value')">
    <button
      type="button"
      class="qty-stepper__btn"
      :class="{ 'qty-stepper__btn--remove': showRemove }"
      :disabled="disabled || (!removable && atMin)"
      :aria-label="showRemove ? t('base.qty.remove') : t('base.qty.decrease')"
      data-test="decrease"
      @pointerdown="startRepeat(-1)"
      @pointerup="releaseHold"
      @pointerleave="abandonHold"
      @pointercancel="cancelHold"
      @contextmenu.prevent
      @click="onClick(-1)"
    >
      <q-icon :name="showRemove ? 'o_delete' : 'o_remove'" size="22px" />
    </button>
    <input
      v-if="editing"
      ref="field"
      v-model="typed"
      type="text"
      inputmode="decimal"
      autocomplete="off"
      maxlength="8"
      class="qty-stepper__value qty-stepper__input"
      :aria-label="t('base.qty.type')"
      data-test="qty-input"
      @blur="finishTyping"
      @keydown.enter.prevent="finishTyping"
      @keydown.esc.prevent="editing = false"
    >
    <button v-else type="button" class="qty-stepper__value qty-stepper__edit" :disabled="disabled" :title="t('base.qty.type')" data-test="qty-value" @click="startTyping">
      <output aria-live="polite">{{ label }}</output>
    </button>
    <button
      type="button"
      class="qty-stepper__btn"
      :disabled="disabled || atMax"
      :aria-label="t('base.qty.increase')"
      data-test="increase"
      @pointerdown="startRepeat(1)"
      @pointerup="releaseHold"
      @pointerleave="abandonHold"
      @pointercancel="cancelHold"
      @contextmenu.prevent
      @click="onClick(1)"
    >
      <q-icon name="o_add" size="22px" />
    </button>
  </div>
</template>

<style scoped>
.qty-stepper {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  padding: var(--space-1);
  background: var(--surface-2);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  touch-action: manipulation;
  user-select: none;
}
.qty-stepper__btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--touch);
  height: var(--touch);
  border: 0;
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--primary);
  cursor: pointer;
}
.qty-stepper__btn--remove { color: var(--danger); }
.qty-stepper__btn:disabled { color: var(--line-strong); cursor: not-allowed; }
.qty-stepper__value {
  min-width: 72px;
  text-align: center;
  font-size: var(--text-lg);
  line-height: 24px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--ink);
}
.qty-stepper__edit { height: var(--touch); padding: 0; border: 0; border-bottom: 1px dashed var(--line-strong); background: none; font-family: inherit; cursor: text; }
.qty-stepper__edit:disabled { border-bottom-color: transparent; cursor: not-allowed; }
.qty-stepper__input { width: 72px; height: var(--touch); padding: 0; border: 0; border-radius: var(--radius-sm); background: var(--surface); font-family: inherit; user-select: text; }
.qty-stepper--compact .qty-stepper__edit, .qty-stepper--compact .qty-stepper__input { height: calc(var(--space-10) + var(--space-1)); }
.qty-stepper--compact .qty-stepper__input { width: 0; }
.qty-stepper--compact { display: flex; width: 100%; box-sizing: border-box; gap: 0; padding: 2px; }
.qty-stepper--compact .qty-stepper__btn { flex: 0 0 auto; width: var(--space-10); height: calc(var(--space-10) + var(--space-1)); }
.qty-stepper--compact .qty-stepper__value { flex: 1 1 auto; min-width: 0; font-size: var(--text-md); white-space: nowrap; }
</style>
