<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'
import { useSessionStore } from '../../core/stores/session'
import { accountPath, customerSignInPath, isCustomer } from '../../core/auth/access'

useSurfaceLocale('customer')
const { t } = useI18n()
const session = useSessionStore()
const title = computed(() => t('layout.title', { app: t('app.name'), section: t('customer.title') }))
const signedInCustomer = computed(() => isCustomer(session.roles))

onMounted(() => {
  void session.ensureLoaded()
})
</script>

<template>
  <q-layout view="hHh lpR fFf">
    <q-header class="bg-primary text-white">
      <ImpersonationBanner />
      <q-toolbar>
        <q-toolbar-title data-test="layout-title">{{ title }}</q-toolbar-title>
        <LocaleSwitch />
        <router-link v-if="signedInCustomer" data-test="profile-link" class="customer-header__link" :to="accountPath" :aria-label="t('account.profile')">
          <q-icon name="account_circle" size="24px" />
          <span>{{ t('account.profile') }}</span>
        </router-link>
        <router-link v-else-if="session.status === 'signed_out'" data-test="sign-in-link" class="customer-header__link" :to="customerSignInPath">
          <q-icon name="login" size="24px" />
          <span>{{ t('account.signIn') }}</span>
        </router-link>
      </q-toolbar>
    </q-header>
    <q-page-container>
      <router-view />
    </q-page-container>
  </q-layout>
</template>

<style scoped>
.customer-header__link {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  min-height: var(--touch);
  margin-left: var(--space-2);
  padding: 0 var(--space-3);
  border-radius: var(--radius-pill);
  color: var(--ink-inverse);
  font-weight: 600;
  text-decoration: none;
}
.customer-header__link:focus-visible { outline: 2px solid var(--ink-inverse); }
</style>
