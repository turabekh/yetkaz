<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import AccountLinks from './AccountLinks.vue'
import { useSessionStore } from '../../../core/stores/session'
import { useLocaleStore } from '../../../core/stores/locale'
import { customerErrorKey } from '../../../core/i18n/errors'
import { formatPhone } from '../../../core/domain/phone'
import type { CustomerLocale } from '../../../core/api/types'

const { t } = useI18n()
const session = useSessionStore()
const locale = useLocaleStore()
const router = useRouter()
const languages: readonly CustomerLocale[] = ['uz', 'ru']

function serverLocale(): CustomerLocale {
  return session.me?.locale === 'ru' ? 'ru' : 'uz'
}

const fullName = ref(session.me?.full_name ?? '')
const language = ref<CustomerLocale>(serverLocale())
const saved = ref(false)
const phoneText = computed(() => formatPhone(session.me?.phone))
const errorText = computed(() => (session.profileError ? t(customerErrorKey(session.profileError)) : ''))
const dirty = computed(() => fullName.value.trim() !== (session.me?.full_name ?? '') || language.value !== serverLocale())

watch([fullName, language], () => {
  saved.value = false
})

async function save() {
  const ok = await session.updateProfile({ full_name: fullName.value.trim(), locale: language.value })
  if (ok) {
    locale.choose(serverLocale())
    saved.value = true
    return
  }
  language.value = serverLocale()
}

async function signOut() {
  await session.logout()
  await router.replace('/')
}
</script>

<template>
  <form class="account" novalidate @submit.prevent="save">
    <h1 class="account__title">{{ t('account.profileTitle') }}</h1>
    <label class="account-field">
      <span class="account-field__label">{{ t('account.fullName') }}</span>
      <input v-model="fullName" data-test="full-name" class="account__input" name="name" autocomplete="name" maxlength="100">
    </label>
    <div class="account-field">
      <span class="account-field__label">{{ t('account.phone') }}</span>
      <span data-test="phone" class="account__readonly">{{ phoneText }}</span>
    </div>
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
    <p v-if="saved" data-test="account-saved" class="account__notice" role="status">
      <q-icon name="check_circle" size="20px" />
      <span>{{ t('account.saved') }}</span>
    </p>
    <AccountLinks />
    <div class="account__actions">
      <AppButton
        data-test="save"
        type="submit"
        size="lg"
        block
        icon="save"
        :label="t('account.save')"
        :loading="session.profilePending"
        :disabled="!dirty || fullName.trim() === ''"
      />
      <AppButton
        data-test="sign-out"
        variant="secondary"
        block
        icon="logout"
        :label="t('account.signOut')"
        :loading="session.pending"
        @click="signOut"
      />
    </div>
  </form>
</template>

<style scoped src="./account.css"></style>
