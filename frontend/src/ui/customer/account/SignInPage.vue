<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import PhoneField from './PhoneField.vue'
import PasswordField from './PasswordField.vue'
import { useSessionStore } from '../../../core/stores/session'
import { useLocaleStore } from '../../../core/stores/locale'
import { customerLanding, customerRegisterPath } from '../../../core/auth/access'
import { customerErrorKey } from '../../../core/i18n/errors'
import { isCompleteNational } from '../../../core/domain/phone'
import type { Locale } from '../../../core/i18n'

const { t } = useI18n()
const session = useSessionStore()
const locale = useLocaleStore()
const route = useRoute()
const router = useRouter()

const phone = ref('')
const password = ref('')
const errorText = computed(() => (session.errorCode ? t(customerErrorKey(session.errorCode)) : ''))
const registerLink = computed(() => ({ path: customerRegisterPath, query: route.query.next ? { next: route.query.next } : {} }))
const ready = computed(() => isCompleteNational(phone.value) && password.value !== '')

onMounted(() => session.clearError())

async function submit() {
  if (!ready.value) return
  const ok = await session.loginCustomer({ phone: phone.value, password: password.value })
  if (!ok) return
  password.value = ''
  if (session.me) locale.choose(session.me.locale as Locale)
  await router.replace(customerLanding(route.query.next))
}
</script>

<template>
  <form class="account" novalidate @submit.prevent="submit">
    <h1 class="account__title">{{ t('account.signInTitle') }}</h1>
    <PhoneField v-model="phone" />
    <PasswordField v-model="password" autocomplete="current-password" />
    <p v-if="errorText" data-test="account-error" class="account__error" role="alert">
      <q-icon name="error_outline" size="20px" />
      <span>{{ errorText }}</span>
    </p>
    <div class="account__actions">
      <AppButton
        data-test="submit"
        type="submit"
        size="lg"
        block
        icon="login"
        :label="t('account.signIn')"
        :loading="session.pending"
        :disabled="!ready"
      />
      <p class="account__switch">
        <span>{{ t('account.noAccount') }}</span>
        <router-link data-test="register-link" class="account__link" :to="registerLink">{{ t('account.register') }}</router-link>
      </p>
      <router-link data-test="staff-login-link" class="account__link account__link--quiet" to="/login">{{ t('customerNav.staffSignIn') }}</router-link>
    </div>
  </form>
</template>

<style scoped src="./account.css"></style>
