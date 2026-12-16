<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useBrandName } from '../base/useBrandName'
import { useRoute, useRouter } from 'vue-router'
import AppButton from '../base/AppButton.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'
import { useSessionStore } from '../../core/stores/session'
import { customerRegisterPath, customerSignInPath, landingAfterLogin } from '../../core/auth/access'
import { looksLikePhone } from '../../core/domain/phone'
import { translateErrorCode } from '../../core/i18n/errors'

useSurfaceLocale('staff')
const { t } = useI18n()
const brandName = useBrandName()
const session = useSessionStore()
const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
const passwordVisible = ref(false)
const phoneLike = computed(() => looksLikePhone(username.value))
const errorText = computed(() => (session.errorCode ? translateErrorCode(t, session.errorCode) : ''))

async function submit() {
  const ok = await session.login({ username: username.value, password: password.value })
  if (!ok) return
  password.value = ''
  passwordVisible.value = false
  await router.replace(landingAfterLogin(route.query.next, session.roles ?? []))
}
</script>

<template>
  <div class="login">
    <ImpersonationBanner />
    <header class="login__header">
      <router-link to="/" data-test="home-link" class="login__brand" :title="t('auth.home')">{{ brandName }}</router-link>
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
      <p v-if="phoneLike" data-test="phone-hint" class="login__hint">
        <q-icon name="info" size="20px" />
        <span>
          {{ t('auth.phoneHint') }}
          <router-link data-test="phone-hint-link" class="login__link" :to="customerSignInPath">{{ t('auth.customerSignIn') }}</router-link>
        </span>
      </p>
      <div class="login__field">
        <label class="login__label" for="login-password">{{ t('auth.password') }}</label>
        <span class="login__password">
          <input
            id="login-password"
            v-model="password"
            data-test="password"
            class="login__password-input"
            name="password"
            :type="passwordVisible ? 'text' : 'password'"
            autocomplete="current-password"
            required
          >
          <button
            type="button"
            data-test="toggle-password"
            class="login__password-toggle"
            :aria-pressed="passwordVisible ? 'true' : 'false'"
            :aria-label="passwordVisible ? t('auth.hidePassword') : t('auth.showPassword')"
            @click="passwordVisible = !passwordVisible"
          >
            <q-icon :name="passwordVisible ? 'visibility_off' : 'visibility'" size="24px" />
          </button>
        </span>
      </div>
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
        <p data-test="customer-links" class="login__customer">
          <span>{{ t('auth.customerPrompt') }}</span>
          <router-link data-test="customer-sign-in-link" class="login__link" :to="customerSignInPath">{{ t('auth.customerSignIn') }}</router-link>
          <span aria-hidden="true">·</span>
          <router-link data-test="customer-register-link" class="login__link" :to="customerRegisterPath">{{ t('auth.customerRegister') }}</router-link>
        </p>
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
.login__brand { font-size: var(--text-xl); font-weight: 700; color: inherit; text-decoration: none; border-radius: var(--radius-sm); }
.login__brand:hover { text-decoration: underline; }
.login__brand:focus-visible { outline: 2px solid var(--ink-inverse); outline-offset: 2px; }
.login__password {
  display: flex;
  align-items: center;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
}
.login__password:focus-within { outline: 2px solid var(--primary); outline-offset: 1px; border-color: var(--primary); }
.login__password-input {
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
.login__password-toggle {
  min-width: var(--touch);
  min-height: var(--touch);
  border: 0;
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
}
.login__hint {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  margin: 0;
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface);
  border: 1px solid var(--line);
  color: var(--ink-2);
  font-size: var(--text-md);
}
.login__link { color: var(--primary); font-weight: 600; }
.login__customer {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: var(--space-1) var(--space-2);
  margin: var(--space-3) 0 0;
  font-size: var(--text-md);
  color: var(--ink-2);
}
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
@media (min-width: 600px) {
  .login__actions { position: static; margin-top: var(--space-2); padding-bottom: var(--space-6); }
}
</style>
