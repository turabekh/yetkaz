<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useBrandName } from '../base/useBrandName'
import { useRoute } from 'vue-router'
import SignOutButton from '../base/SignOutButton.vue'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'
import { useSessionStore } from '../../core/stores/session'
import { safeNext } from '../../core/auth/access'

useSurfaceLocale('staff')
const { t } = useI18n()
const brandName = useBrandName()
const route = useRoute()
const session = useSessionStore()
const from = computed(() => safeNext(route.query.from))
const signedInAs = computed(() => (session.me ? t('auth.signedInAs', { username: session.me.username ?? session.me.phone ?? '' }) : ''))
</script>

<template>
  <div class="forbidden">
    <ImpersonationBanner />
    <header class="forbidden__header">
      <span class="forbidden__brand">{{ brandName }}</span>
      <LocaleSwitch />
    </header>
    <main class="forbidden__body">
      <q-icon name="lock_outline" size="48px" class="forbidden__icon" />
      <h1 data-test="forbidden-title" class="forbidden__title">{{ t('auth.forbiddenTitle') }}</h1>
      <p class="forbidden__text">{{ t('auth.forbiddenText') }}</p>
      <p v-if="signedInAs" class="forbidden__text">{{ signedInAs }}</p>
      <div class="forbidden__actions">
        <SignOutButton block :next="from" />
        <router-link to="/" class="forbidden__home">{{ t('auth.goHome') }}</router-link>
      </div>
    </main>
  </div>
</template>

<style scoped>
.forbidden { min-height: 100vh; display: flex; flex-direction: column; background: var(--ground); color: var(--ink); }
.forbidden__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--space-2) var(--space-4);
  background: var(--primary);
  color: var(--ink-inverse);
}
.forbidden__brand { font-size: var(--text-xl); font-weight: 700; }
.forbidden__body {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  width: 100%;
  max-width: 420px;
  margin: 0 auto;
  padding: var(--space-8) var(--space-4) var(--space-4);
}
.forbidden__icon { color: var(--danger); }
.forbidden__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.forbidden__text { color: var(--ink-2); margin: 0; }
.forbidden__actions { margin-top: auto; display: flex; flex-direction: column; gap: var(--space-3); }
.forbidden__home {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: var(--touch);
  color: var(--primary);
  font-weight: 600;
}
</style>
