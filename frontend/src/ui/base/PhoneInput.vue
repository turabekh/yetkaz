<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { caretAfterDigits, formatNational, isCompleteNational, nationalDigits, phoneExample, phonePrefix, remainingDigits } from '../../core/domain/phone'

defineOptions({ inheritAttrs: false })
const model = defineModel<string>({ required: true })
const props = withDefaults(defineProps<{ invalid?: boolean; size?: 'md' | 'lg' }>(), { invalid: false, size: 'md' })
const { t } = useI18n()
const complete = computed(() => isCompleteNational(model.value))
const left = computed(() => remainingDigits(model.value))
const started = computed(() => nationalDigits(model.value).length > 0)

function onInput(event: Event) {
  const input = event.target as HTMLInputElement
  const typed = input.value
  const caret = input.selectionStart ?? typed.length
  const atEnd = caret >= typed.length
  const formatted = formatNational(typed)
  model.value = formatted
  input.value = formatted
  if (atEnd || document.activeElement !== input) return
  const position = caretAfterDigits(formatted, nationalDigits(typed.slice(0, caret)).length)
  input.setSelectionRange(position, position)
}
</script>

<template>
  <span class="phone-input" :class="`phone-input--${props.size}`">
    <span class="phone-input__box" :class="{ 'phone-input__box--invalid': props.invalid }">
      <span class="phone-input__prefix" data-test="phone-prefix" aria-hidden="true">{{ phonePrefix }}</span>
      <input
        class="phone-input__input"
        type="tel"
        inputmode="tel"
        :placeholder="phoneExample"
        v-bind="$attrs"
        :value="model"
        :aria-invalid="props.invalid ? true : undefined"
        @input="onInput"
      >
      <q-icon v-if="complete" class="phone-input__done" name="check_circle" size="24px" :aria-label="t('phone.complete')" data-test="phone-complete" />
    </span>
    <span v-if="started && !complete" class="phone-input__left" data-test="phone-left">{{ t('phone.left', { n: left }) }}</span>
  </span>
</template>

<style scoped>
.phone-input { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 400; }
.phone-input--md { font-size: var(--text-md); }
.phone-input--lg { font-size: var(--text-lg); }
.phone-input__box {
  display: flex;
  align-items: center;
  min-height: var(--touch);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
}
.phone-input__box:focus-within { outline: 2px solid var(--primary); outline-offset: 1px; border-color: var(--primary); }
.phone-input__box--invalid, .phone-input__box--invalid:focus-within { border-color: var(--danger); outline-color: var(--danger); }
.phone-input__prefix { padding: 0 var(--space-2) 0 var(--space-3); color: var(--ink-2); }
.phone-input__input {
  flex: 1;
  min-width: 0;
  min-height: var(--touch);
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  letter-spacing: 0.02em;
  word-spacing: 0.2em;
  outline: none;
}
.phone-input__done { margin: 0 var(--space-3) 0 var(--space-2); color: var(--primary); }
.phone-input__left { font-size: var(--text-sm); color: var(--ink-2); }
</style>
