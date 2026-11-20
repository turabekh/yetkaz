<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import SignOutButton from '../base/SignOutButton.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'
import { courierRoles, hasAnyRole, operationsRoles, pickRoles, sellRoles } from '../../core/auth/access'
import { useSessionStore } from '../../core/stores/session'

useSurfaceLocale('staff')
const { t } = useI18n()
const session = useSessionStore()
const title = computed(() => t('layout.title', { app: t('app.name'), section: t('staff.title') }))
const canSell = computed(() => hasAnyRole(session.roles ?? null, sellRoles))
const canPick = computed(() => hasAnyRole(session.roles ?? null, pickRoles))
const canDeliver = computed(() => hasAnyRole(session.roles ?? null, courierRoles))
const canOperate = computed(() => hasAnyRole(session.roles ?? null, operationsRoles))
const navItems = computed(() =>
  [
    { to: '/staff', icon: 'home', label: t('staffNav.home'), test: 'nav-home', show: true },
    { to: '/staff/picking', icon: 'checklist', label: t('staffNav.picking'), test: 'nav-picking', show: canPick.value },
    { to: '/staff/courier', icon: 'local_shipping', label: t('staffNav.courier'), test: 'nav-courier', show: canDeliver.value },
    { to: '/staff/operations', icon: 'view_kanban', label: t('staffNav.operations'), test: 'nav-operations', show: canOperate.value },
    { to: '/staff/quick-sell', icon: 'point_of_sale', label: t('staffNav.quickSell'), test: 'nav-quick-sell', show: canSell.value },
    { to: '/staff/sales', icon: 'receipt_long', label: t('staffNav.sales'), test: 'nav-sales', show: canSell.value }
  ].filter((item) => item.show)
)
</script>

<template>
  <q-layout view="hHh lpR fFf">
    <q-header class="bg-primary text-white">
      <ImpersonationBanner />
      <q-toolbar>
        <q-toolbar-title data-test="layout-title">{{ title }}</q-toolbar-title>
        <LocaleSwitch />
        <router-link to="/staff/profile" class="layout-profile-link" data-test="staff-profile-link" :aria-label="t('staffProfile.open')">
          <q-icon name="account_circle" size="24px" />
        </router-link>
        <SignOutButton class="q-ml-sm" />
      </q-toolbar>
      <nav class="staff-nav" :aria-label="t('staffHome.label')">
        <router-link v-for="item in navItems" :key="item.to" :to="item.to" class="staff-nav__link" :data-test="item.test">
          <q-icon :name="item.icon" size="20px" />
          <span>{{ item.label }}</span>
        </router-link>
      </nav>
    </q-header>
    <q-page-container>
      <router-view />
    </q-page-container>
  </q-layout>
</template>

<style scoped>
.layout-profile-link { display: inline-flex; align-items: center; justify-content: center; min-width: var(--touch); min-height: var(--touch); margin-left: var(--space-2); color: var(--ink-inverse); border-radius: var(--radius-pill); }
.layout-profile-link:focus-visible { outline: 2px solid var(--ink-inverse); }
.staff-nav { display: flex; gap: var(--space-1); padding: 0 var(--space-2) var(--space-1); }
.staff-nav__link {
  flex: 1; min-height: var(--touch); display: flex; align-items: center; justify-content: center; gap: var(--space-1);
  color: inherit; text-decoration: none; font-size: var(--text-sm); border-radius: var(--radius-sm);
}
.staff-nav__link.router-link-exact-active { background: var(--primary-tint); color: var(--primary); font-weight: 600; }
</style>
