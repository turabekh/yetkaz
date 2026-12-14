<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import PhoneField from './PhoneField.vue'
import PasswordField from './PasswordField.vue'
import { useSessionStore } from '../../../core/stores/session'
import { useLocaleStore } from '../../../core/stores/locale'
import { customerLanding, customerSignInPath } from '../../../core/auth/access'
import { customerErrorKey } from '../../../core/i18n/errors'
import { isCompleteNational } from '../../../core/domain/phone'
import type { CustomerLocale } from '../../../core/api/types'

const { t } = useI18n()
const session = useSessionStore()
const locale = useLocaleStore()
const route = useRoute()
const router = useRouter()

const fullName = ref('')
const phone = ref('')
const password = ref('')
const language = ref<CustomerLocale>(locale.locale === 'ru' ? 'ru' : 'uz')
const languages: readonly CustomerLocale[] = ['uz', 'ru']
const errorText = computed(() => (session.errorCode ? t(customerErrorKey(session.errorCode)) : ''))
const signInLink = computed(() => ({ path: customerSignInPath, query: route.query.next ? { next: route.query.next } : {} }))
const ready = computed(() => fullName.value.trim() !== '' && isCompleteNational(phone.value) && password.value.length >= 8)

onMounted(() => session.clearError())

async function submit() {
  if (!ready.value) return
  const ok = await session.registerCustomer({
    phone: phone.value,
    password: password.value,
    full_name: fullName.value,
    locale: language.value
  })
  if (!ok) return
  password.value = ''
  locale.choose(language.value)
  await router.replace(customerLanding(route.query.next))
}
</script>

<template>
  <form class="account" novalidate @submit.prevent="submit">
    <h1 class="account__title">{{ t('account.registerTitle') }}</h1>
    <p v-if="route.query.next === '/cart'" class="account__why" role="note" data-test="register-why">{{ t('cart.phoneWhy') }}</p>
    <label class="account-field">
      <span class="account-field__label">{{ t('account.fullName') }}</span>
      <input v-model="fullName" data-test="full-name" class="account__input" name="name" autocomplete="name" maxlength="100" required>
    </label>
    <PhoneField v-model="phone" />
    <PasswordField v-model="password" autocomplete="new-password" :hint="t('account.passwordHint')" />
    <label class="account-field">
      <span class="account-field__label">{{ t('account.language') }}</span>
      <select v-model="language" data-test="language" class="account__select" name="language">
        <option v-for="code in languages" :key="code" :value="code" :lang="code">{{ t(`locale.names.${code}`) }}</option>
      </select>
    </label>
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
        icon="person_add"
        :label="t('account.register')"
        :loading="session.pending"
        :disabled="!ready"
      />
      <p class="account__switch">
        <span>{{ t('account.haveAccount') }}</span>
        <router-link data-test="sign-in-link" class="account__link" :to="signInLink">{{ t('account.signIn') }}</router-link>
      </p>
    </div>
  </form>
</template>

<style scoped src="./account.css"></style>
