<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useQuasar } from 'quasar'
import { useSessionStore } from '../../core/stores/session'
import { computed, watch } from 'vue'
import { visibleNav } from '../../core/domain/adminNav'
import { useDevStore } from '../../core/stores/dev'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import SignOutButton from '../base/SignOutButton.vue'
import NewOrderAlertsHeader from '../staff/alerts/NewOrderAlertsHeader.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'

useSurfaceLocale('admin')
const { t } = useI18n()
const $q = useQuasar()
const compactHeader = computed(() => $q.screen.width > 0 && $q.screen.width < 480)
const session = useSessionStore()
const title = computed(() => t('layout.title', { app: t('app.name'), section: t('admin.title') }))
const dev = useDevStore()
const navItems = computed(() => visibleNav(session.roles, undefined, dev.available))
watch(
  () => (session.status === 'signed_in' ? session.me?.id ?? null : null),
  (userId) => void dev.loadAvailability(userId),
  { immediate: true }
)
</script>

<template>
  <q-layout view="hHh lpR fFf">
    <q-header class="bg-primary text-white">
      <ImpersonationBanner />
      <q-toolbar>
        <q-toolbar-title class="layout-title" data-test="layout-title">{{ title }}</q-toolbar-title>
        <NewOrderAlertsHeader />
        <LocaleSwitch />
        <router-link to="/staff/profile" class="layout-profile-link" data-test="staff-profile-link" :aria-label="t('staffProfile.open')">
          <q-icon name="account_circle" size="24px" />
        </router-link>
        <SignOutButton class="q-ml-sm" :compact="compactHeader" />
      </q-toolbar>
    </q-header>
    <q-page-container>
      <div class="admin-shell">
        <nav class="admin-nav" :aria-label="t('adminNav.label')" data-test="admin-nav">
          <router-link
            v-for="item in navItems"
            :key="item.name"
            :to="item.to"
            class="admin-nav__item"
            exact-active-class="admin-nav__item--active"
            :data-test="`nav-${item.name}`"
          >
            <q-icon :name="item.icon" size="20px" />
            <span>{{ t(item.labelKey) }}</span>
          </router-link>
        </nav>
        <main class="admin-shell__content">
          <router-view />
        </main>
      </div>
    </q-page-container>
  </q-layout>
</template>

<style scoped>
.layout-title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.layout-profile-link { display: inline-flex; align-items: center; justify-content: center; min-width: var(--touch); min-height: var(--touch); margin-left: var(--space-2); color: var(--ink-inverse); border-radius: var(--radius-pill); }
.layout-profile-link:focus-visible { outline: 2px solid var(--ink-inverse); }
.admin-shell { display: flex; align-items: stretch; min-height: 100%; background: var(--ground); }
.admin-nav {
  flex: 0 0 220px;
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  padding: var(--space-3);
  background: var(--surface);
  border-right: 1px solid var(--line);
}
.admin-nav__item {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border-radius: var(--radius-md);
  color: var(--ink);
  font-size: var(--text-sm);
  text-decoration: none;
}
.admin-nav__item:hover { background: var(--surface-2); }
.admin-nav__item--active { background: var(--primary-tint); color: var(--primary); font-weight: 600; }
.admin-shell__content { flex: 1 1 auto; min-width: 0; }
@media (max-width: 600px) {
  .admin-shell { flex-direction: column; }
  .admin-nav {
    flex: 0 0 auto;
    flex-direction: row;
    flex-wrap: wrap;
    border-right: 0;
    border-bottom: 1px solid var(--line);
  }
}
</style>
