<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import AppButton from '../base/AppButton.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'
import { useSessionStore } from '../../core/stores/session'
import { landingAfterLogin } from '../../core/auth/access'
import { translateErrorCode } from '../../core/i18n/errors'

useSurfaceLocale('staff')
const { t } = useI18n()
const session = useSessionStore()
const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
const errorText = computed(() => (session.errorCode ? translateErrorCode(t, session.errorCode) : ''))

async function submit() {
  const ok = await session.login({ username: username.value, password: password.value })
  if (!ok) return
  password.value = ''
  await router.replace(landingAfterLogin(route.query.next, session.roles ?? []))
}
</script>

<template>
  <div class="login">
    <ImpersonationBanner />
    <header class="login__header">
      <span class="login__brand">{{ t('app.name') }}</span>
      <LocaleSwitch />
    </header>
    <form class="login__form" novalidate @submit.prevent="submit">
      <h1 class="login__title">{{ t('auth.title') }}</h1>
      <label class="login__field">
        <span class="login__label">{{ t('auth.username') }}</span>
        <input
          v-model="username"
          data-test="username"
          class="login__input"
          name="username"
          autocomplete="username"
          autocapitalize="none"
          spellcheck="false"
          required
        >
      </label>
      <label class="login__field">
        <span class="login__label">{{ t('auth.password') }}</span>
        <input
          v-model="password"
          data-test="password"
          class="login__input"
          name="password"
          type="password"
          autocomplete="current-password"
          required
        >
      </label>
      <p v-if="errorText" data-test="login-error" class="login__error" role="alert">
        <q-icon name="error_outline" size="20px" />
        <span>{{ errorText }}</span>
      </p>
      <div class="login__actions">
        <AppButton
          data-test="submit"
          type="submit"
          size="lg"
          block
          icon="login"
          :label="t('auth.submit')"
          :loading="session.pending"
          :disabled="!username || !password"
        />
      </div>
    </form>
  </div>
</template>

<style scoped>
.login { min-height: 100vh; display: flex; flex-direction: column; background: var(--ground); color: var(--ink); }
.login__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--space-2) var(--space-4);
  background: var(--primary);
  color: var(--ink-inverse);
}
.login__brand { font-size: var(--text-xl); font-weight: 700; }
.login__form {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  width: 100%;
  max-width: 420px;
  margin: 0 auto;
  padding: var(--space-6) var(--space-4) 0;
}
.login__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0 0 var(--space-2); }
.login__field { display: flex; flex-direction: column; gap: var(--space-1); }
.login__label { font-size: var(--text-md); font-weight: 600; color: var(--ink-2); }
.login__input {
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-size: var(--text-lg);
}
.login__input:focus-visible { outline: 2px solid var(--primary); outline-offset: 1px; border-color: var(--primary); }
.login__error {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--danger-tint);
  color: var(--danger);
  font-size: var(--text-md);
}
.login__actions {
  position: sticky;
  bottom: 0;
  margin-top: auto;
  padding: var(--space-4) 0 calc(var(--space-4) + env(safe-area-inset-bottom));
  background: var(--ground);
}
</style>
