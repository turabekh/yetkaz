<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from './AppButton.vue'

export type MicState = 'idle' | 'recording' | 'sending' | 'error'

const props = withDefaults(defineProps<{ state?: MicState; elapsedSeconds?: number; cancelDistance?: number; disabled?: boolean; hint?: string | undefined; floating?: boolean; latchMs?: number }>(), {
  state: 'idle',
  floating: false,
  disabled: false,
  hint: undefined,
  elapsedSeconds: 0,
  cancelDistance: 80,
  latchMs: 500
})
const emit = defineEmits<{ start: []; stop: []; cancel: [] }>()
const { t } = useI18n()

let origin: { x: number; y: number } | undefined
let holding = false
let pressedAt = 0
const latched = ref(false)

const tapMode = computed(() => latched.value && props.state === 'recording')
const timer = computed(() => {
  const total = Math.max(0, Math.floor(props.elapsedSeconds))
  return `${Math.floor(total / 60)}:${(total % 60).toString().padStart(2, '0')}`
})
const icon = computed(() => (tapMode.value ? 'o_send' : props.state === 'error' ? 'o_mic_off' : props.state === 'sending' ? 'o_upload' : 'o_mic'))
const hint = computed(() => (tapMode.value ? t('base.mic.tapToSend') : props.hint ?? t(`base.mic.${props.state}`)))

watch(
  () => props.state,
  (next, previous) => {
    if (next === 'recording' || (previous !== 'recording' && next === 'idle')) return
    holding = false
    origin = undefined
    latched.value = false
  }
)

onBeforeUnmount(() => {
  if (!latched.value) return
  latched.value = false
  emit('cancel')
})

function begin() {
  if (latched.value) {
    latched.value = false
    if (props.state === 'recording') {
      origin = undefined
      emit('stop')
      return
    }
  }
  if (holding || props.disabled || props.state === 'sending') return
  holding = true
  pressedAt = performance.now()
  emit('start')
}

function finish() {
  if (!holding) return
  holding = false
  origin = undefined
  if (props.latchMs > 0 && performance.now() - pressedAt < props.latchMs) {
    latched.value = true
    return
  }
  emit('stop')
}

function cancel() {
  if (!holding && !latched.value) return
  holding = false
  latched.value = false
  origin = undefined
  emit('cancel')
}

function sendLatched() {
  if (!latched.value) return
  latched.value = false
  emit('stop')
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

function onPointerCancel() {
  if (holding) cancel()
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
  <div class="mic" :class="[`mic--${state}`, { 'mic--latched': tapMode }]">
    <button
      type="button"
      class="mic__button"
      :aria-label="tapMode ? t('base.mic.send') : t('base.mic.label')"
      :disabled="disabled"
      :aria-pressed="state === 'recording' ? 'true' : 'false'"
      :aria-busy="state === 'sending' ? 'true' : undefined"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="finish"
      @pointercancel="onPointerCancel"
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
    <Teleport v-if="floating && state === 'recording'" to="body">
      <div class="mic-float" :class="{ 'mic-float--latched': tapMode }" :role="tapMode ? 'group' : 'status'" :aria-label="tapMode ? t('base.mic.label') : undefined" data-test="mic-float" @keydown.esc="cancel">
        <span class="mic-float__dot" aria-hidden="true" />
        <span class="mic-wave mic-wave--wide" aria-hidden="true"><i v-for="n in 16" :key="n" :style="{ animationDelay: `${(n * 137) % 900}ms` }" /></span>
        <span class="mic-float__timer">{{ timer }}</span>
        <span class="mic-float__text" :role="tapMode ? 'status' : undefined">{{ tapMode ? t('base.mic.latched') : t('base.mic.listening') }}</span>
        <div v-if="tapMode" class="mic-float__actions">
          <AppButton :label="t('base.mic.cancel')" variant="quiet" icon="o_close" data-test="mic-float-cancel" @click="cancel" />
          <AppButton :label="t('base.mic.send')" icon="o_send" data-test="mic-float-send" @click="sendLatched" />
        </div>
      </div>
    </Teleport>
    <div class="mic__caption">
      <span v-if="state === 'recording' && !floating" class="mic-wave" aria-hidden="true" data-test="mic-wave"><i v-for="n in 9" :key="n" :style="{ animationDelay: `${(n * 137) % 900}ms` }" /></span>
      <span v-if="state === 'recording'" class="mic__timer">{{ timer }}</span>
      <span aria-live="polite">{{ hint }}</span>
      <span v-if="state === 'recording' && !tapMode" class="mic__cancel-hint">{{ t('base.mic.cancelHint') }}</span>
      <button v-if="tapMode && !floating" type="button" class="mic__cancel" data-test="mic-cancel" @click="cancel">{{ t('base.mic.cancel') }}</button>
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
.mic__cancel { min-height: var(--touch); padding: 0 var(--space-4); border: 0; border-radius: var(--radius-md); background: transparent; color: var(--ink); font: inherit; font-weight: 600; text-decoration: underline; cursor: pointer; }
.mic__cancel:focus-visible { outline: 2px solid var(--primary); }
@keyframes mic-pulse {
  from { transform: scale(1); opacity: 0.8; }
  to { transform: scale(1.25); opacity: 0; }
}
@media (prefers-reduced-motion: reduce) {
  .mic__ring { animation: none; opacity: 0.6; }
}
</style>

<style>
.mic-wave { display: inline-flex; align-items: center; gap: 3px; height: var(--space-6); }
.mic-wave i { display: block; width: 3px; height: 100%; border-radius: var(--radius-pill); background: var(--danger); transform: scaleY(0.25); animation: mic-wave 900ms ease-in-out infinite; }
.mic-wave--wide { flex: 1 1 auto; justify-content: center; gap: 4px; height: var(--space-8); }
.mic-wave--wide i { width: 4px; }
.mic-float { position: fixed; z-index: 7000; top: calc(var(--space-3) + env(safe-area-inset-top, 0px)); left: var(--space-3); right: var(--space-3); display: flex; align-items: center; gap: var(--space-3); max-width: 480px; margin: 0 auto; padding: var(--space-3) var(--space-4); border-radius: var(--radius-lg); background: var(--surface); color: var(--ink); box-shadow: var(--shadow-2); border: 1px solid var(--line); flex-wrap: wrap; pointer-events: none; }
.mic-float__dot { width: var(--space-3); height: var(--space-3); border-radius: 50%; background: var(--danger); animation: mic-blink 1s ease-in-out infinite; }
.mic-float__timer { font-size: var(--text-lg); font-weight: 700; font-variant-numeric: tabular-nums; }
.mic-float--latched { pointer-events: auto; }
.mic-float__actions { flex: 1 0 100%; display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-2); }
.mic-float__actions .app-button { min-width: 0; min-height: var(--touch); }
.mic-float__text { flex: 1 0 100%; font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); text-align: center; }
@keyframes mic-wave { 0%, 100% { transform: scaleY(0.25); } 50% { transform: scaleY(1); } }
@keyframes mic-blink { 0%, 100% { opacity: 1; } 50% { opacity: 0.3; } }
@media (prefers-reduced-motion: reduce) {
  .mic-wave i { animation: none; transform: scaleY(0.6); }
  .mic-float__dot { animation: none; }
}
</style>
