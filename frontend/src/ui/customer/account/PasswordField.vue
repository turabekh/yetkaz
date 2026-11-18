<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'

const model = defineModel<string>({ required: true })
defineProps<{ autocomplete: 'current-password' | 'new-password'; hint?: string }>()
const { t } = useI18n()
const visible = ref(false)
</script>

<template>
  <div class="account-field">
    <label class="account-field__label" for="account-password">{{ t('account.password') }}</label>
    <span class="password-field">
      <input
        id="account-password"
        v-model="model"
        data-test="password"
        class="password-field__input"
        name="password"
        :type="visible ? 'text' : 'password'"
        :autocomplete="autocomplete"
        required
      >
      <button
        type="button"
        data-test="toggle-password"
        class="password-field__toggle"
        :aria-pressed="visible ? 'true' : 'false'"
        :aria-label="visible ? t('account.hidePassword') : t('account.showPassword')"
        @click="visible = !visible"
      >
        <q-icon :name="visible ? 'visibility_off' : 'visibility'" size="24px" />
      </button>
    </span>
    <span v-if="hint" class="account-field__hint">{{ hint }}</span>
  </div>
</template>

<style scoped>
.account-field { display: flex; flex-direction: column; gap: var(--space-1); }
.account-field__label { font-size: var(--text-md); font-weight: 600; color: var(--ink-2); }
.account-field__hint { font-size: var(--text-sm); color: var(--ink-2); }
.password-field {
  display: flex;
  align-items: center;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
}
.password-field:focus-within { outline: 2px solid var(--primary); outline-offset: 1px; border-color: var(--primary); }
.password-field__input {
  flex: 1;
  min-width: 0;
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: var(--text-lg);
  outline: none;
}
.password-field__toggle {
  min-width: var(--touch);
  min-height: var(--touch);
  border: 0;
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
}
</style>
