<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { formatNational, hasPhoneProblem, phonePrefix } from '../../../core/domain/phone'

const model = defineModel<string>({ required: true })
const { t } = useI18n()
const invalid = computed(() => hasPhoneProblem(model.value))

function onInput(event: Event) {
  const input = event.target as HTMLInputElement
  model.value = formatNational(input.value)
  input.value = model.value
}
</script>

<template>
  <label class="account-field">
    <span class="account-field__label">{{ t('account.phone') }}</span>
    <span class="phone-field" :class="{ 'phone-field--invalid': invalid }">
      <span class="phone-field__prefix" data-test="phone-prefix">{{ phonePrefix }}</span>
      <input
        :value="model"
        data-test="phone"
        class="phone-field__input"
        name="phone"
        type="tel"
        inputmode="tel"
        autocomplete="tel-national"
        :placeholder="t('account.phoneHint')"
        :aria-invalid="invalid"
        required
        @input="onInput"
      >
    </span>
    <span v-if="invalid" data-test="phone-error" class="phone-field__error" role="alert">
      <q-icon name="error_outline" size="20px" />
      <span>{{ t('errors.account.phone_invalid') }}</span>
    </span>
  </label>
</template>

<style scoped>
.account-field { display: flex; flex-direction: column; gap: var(--space-1); }
.account-field__label { font-size: var(--text-md); font-weight: 600; color: var(--ink-2); }
.phone-field {
  display: flex;
  align-items: center;
  min-height: var(--touch);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
}
.phone-field:focus-within { outline: 2px solid var(--primary); outline-offset: 1px; border-color: var(--primary); }
.phone-field--invalid, .phone-field--invalid:focus-within { border-color: var(--danger); outline-color: var(--danger); }
.phone-field__prefix { padding: 0 var(--space-2) 0 var(--space-3); font-size: var(--text-lg); color: var(--ink-2); }
.phone-field__input {
  flex: 1;
  min-width: 0;
  min-height: var(--touch);
  border: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: var(--text-lg);
  outline: none;
}
.phone-field__error { display: flex; align-items: center; gap: var(--space-1); font-size: var(--text-md); color: var(--danger); }
</style>
