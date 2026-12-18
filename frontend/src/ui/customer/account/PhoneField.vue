<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import PhoneInput from '../../base/PhoneInput.vue'

const model = defineModel<string>({ required: true })
const { t } = useI18n()
</script>

<template>
  <label class="account-field">
    <span class="account-field__label">{{ t('account.phone') }}</span>
    <PhoneInput v-model="model" size="lg" data-test="phone" name="phone" autocomplete="tel-national" required />
  </label>
</template>

<style scoped>
.account-field { display: flex; flex-direction: column; gap: var(--space-1); }
.account-field__label { font-size: var(--text-md); font-weight: 600; color: var(--ink-2); }
</style>
