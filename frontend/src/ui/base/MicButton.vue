<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

export type MicState = 'idle' | 'recording' | 'sending' | 'error'

const props = withDefaults(defineProps<{ state?: MicState; elapsedSeconds?: number; cancelDistance?: number; disabled?: boolean; hint?: string | undefined }>(), {
  state: 'idle',
  disabled: false,
  hint: undefined,
  elapsedSeconds: 0,
  cancelDistance: 80
})
const emit = defineEmits<{ start: []; stop: []; cancel: [] }>()
const { t } = useI18n()

let origin: { x: number; y: number } | undefined
let holding = false

const timer = computed(() => {
  const total = Math.max(0, Math.floor(props.elapsedSeconds))
  return `${Math.floor(total / 60)}:${(total % 60).toString().padStart(2, '0')}`
})
const icon = computed(() => (props.state === 'error' ? 'o_mic_off' : props.state === 'sending' ? 'o_upload' : 'o_mic'))
const hint = computed(() => props.hint ?? t(`base.mic.${props.state}`))

function begin() {
  if (holding || props.disabled || props.state === 'sending') return
  holding = true
  emit('start')
}

function finish() {
  if (!holding) return
  holding = false
  origin = undefined
  emit('stop')
}

function cancel() {
  if (!holding) return
  holding = false
  origin = undefined
  emit('cancel')
}

function onPointerDown(event: PointerEvent) {
  const target = event.currentTarget
  if (target instanceof Element && typeof target.setPointerCapture === 'function') target.setPointerCapture(event.pointerId)
  origin = { x: event.clientX, y: event.clientY }
  begin()
}

function onPointerMove(event: PointerEvent) {
  if (!holding || !origin) return
  if (Math.hypot(event.clientX - origin.x, event.clientY - origin.y) > props.cancelDistance) cancel()
}

function onKeyDown(event: KeyboardEvent) {
  if (event.repeat) return
  if (event.key === 'Escape') return cancel()
  if (event.key === ' ' || event.key === 'Enter') {
    event.preventDefault()
    begin()
  }
}

function onBlur() {
  if (holding && origin === undefined) cancel()
}

function onKeyUp(event: KeyboardEvent) {
  if (event.key === ' ' || event.key === 'Enter') finish()
}
</script>

<template>
  <div class="mic" :class="`mic--${state}`">
    <button
      type="button"
      class="mic__button"
      :aria-label="t('base.mic.label')"
      :disabled="disabled"
      :aria-pressed="state === 'recording' ? 'true' : 'false'"
      :aria-busy="state === 'sending' ? 'true' : undefined"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="finish"
      @pointercancel="cancel"
      @lostpointercapture="finish"
      @keydown="onKeyDown"
      @keyup="onKeyUp"
      @blur="onBlur"
      @contextmenu.prevent
    >
      <span v-if="state === 'recording'" class="mic__ring" aria-hidden="true" />
      <q-spinner v-if="state === 'sending'" size="28px" />
      <q-icon v-else :name="icon" size="32px" />
    </button>
    <div class="mic__caption">
      <span v-if="state === 'recording'" class="mic__timer">{{ timer }}</span>
      <span aria-live="polite">{{ hint }}</span>
      <span v-if="state === 'recording'" class="mic__cancel-hint">{{ t('base.mic.cancelHint') }}</span>
    </div>
  </div>
</template>

<style scoped>
.mic { display: inline-flex; flex-direction: column; align-items: center; gap: var(--space-2); }
.mic__button {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--mic);
  height: var(--mic);
  border: 0;
  border-radius: 50%;
  background: var(--primary);
  color: var(--ink-inverse);
  box-shadow: var(--shadow-2);
  cursor: pointer;
  touch-action: none;
  user-select: none;
}
.mic--recording .mic__button { background: var(--primary-press); }
.mic--error .mic__button { background: var(--danger); }
.mic--sending .mic__button { cursor: progress; }
.mic__button:disabled { background: var(--surface-2); color: var(--ink-2); box-shadow: none; cursor: not-allowed; }
.mic__ring {
  position: absolute;
  inset: -8px;
  border: 3px solid var(--primary);
  border-radius: 50%;
  animation: mic-pulse 1.2s ease-out infinite;
}
.mic__caption {
  display: flex;
  flex-direction: column;
  align-items: center;
  font-size: var(--text-sm);
  line-height: 18px;
  font-weight: 500;
  color: var(--ink-2);
}
.mic--error .mic__caption { color: var(--danger); }
.mic__timer { font-size: var(--text-lg); font-weight: 600; font-variant-numeric: tabular-nums; color: var(--ink); }
.mic__cancel-hint { font-size: var(--text-sm); }
@keyframes mic-pulse {
  from { transform: scale(1); opacity: 0.8; }
  to { transform: scale(1.25); opacity: 0; }
}
@media (prefers-reduced-motion: reduce) {
  .mic__ring { animation: none; opacity: 0.6; }
}
</style>
