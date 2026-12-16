<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../base/AppButton.vue'
import PlatformPasswordField from './PlatformPasswordField.vue'
import { usePlatformStore } from '../../core/stores/platform'
import { errorKey } from '../../core/i18n/errors'

const { t } = useI18n()
const platform = usePlatformStore()
const router = useRouter()

const username = ref('')
const password = ref('')
const tried = ref(false)
const form = ref<HTMLFormElement | null>(null)
const errorText = computed(() => (platform.errorAction === 'login' && platform.errorCode ? t(errorKey(platform.errorCode)) : ''))
const missing = computed(() => {
  if (username.value.trim() === '') return { field: 'platform-username-input', key: 'username' }
  if (password.value === '') return { field: 'platform-password', key: 'password' }
  return null
})

onMounted(() => platform.clearError())

async function submit() {
  if (missing.value) {
    tried.value = true
    form.value?.querySelector<HTMLElement>(`[data-test="${missing.value.field}"]`)?.focus()
    return
  }
  const ok = await platform.login({ username: username.value.trim(), password: password.value })
  if (!ok) return
  password.value = ''
  await router.replace({ name: 'platform-shops' })
}
</script>

<template>
  <form ref="form" class="platform-page" novalidate @submit.prevent="submit">
    <h1 class="platform-page__title">{{ t('platform.login.title') }}</h1>
    <div class="platform-field">
      <label class="platform-field__label" for="platform-username-input">{{ t('platform.login.username') }}</label>
      <input
        id="platform-username-input"
        v-model="username"
        data-test="platform-username-input"
        class="platform-input"
        name="username"
        autocomplete="username"
        autocapitalize="none"
        spellcheck="false"
      >
    </div>
    <PlatformPasswordField id="platform-password" v-model="password" :label="t('platform.login.password')" autocomplete="current-password" />
    <p v-if="errorText" data-test="platform-login-error" class="platform-note platform-note--error" role="alert">
      <q-icon name="error_outline" size="20px" />
      <span>{{ errorText }}</span>
    </p>
    <p v-if="tried && missing" data-test="platform-login-missing" class="platform-note platform-note--error" role="alert">
      <q-icon name="error_outline" size="20px" />
      <span>{{ t(`platform.login.need.${missing.key}`) }}</span>
    </p>
    <div class="platform-actions">
      <AppButton
        data-test="platform-login-submit"
        type="submit"
        size="lg"
        block
        icon="login"
        :label="t('platform.login.submit')"
        :loading="platform.pending.login"
        :disabled="platform.pending.login"
      />
    </div>
  </form>
</template>

<style scoped src="./platform.css"></style>
