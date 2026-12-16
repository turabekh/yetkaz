<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useBrandName } from '../base/useBrandName'
import { useQuasar } from 'quasar'
import { useSessionStore } from '../../core/stores/session'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { navSections, visibleNav } from '../../core/domain/adminNav'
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
const localeInMenu = computed(() => $q.screen.width > 0 && $q.screen.width < 600)
const session = useSessionStore()
const brandName = useBrandName()
const title = computed(() => t('layout.title', { app: brandName.value, section: t('admin.title') }))
const dev = useDevStore()
const navItems = computed(() => visibleNav(session.roles, undefined, dev.available))
const sections = computed(() => navSections(navItems.value))
const route = useRoute()
const menuOpen = ref(false)
watch(() => route.fullPath, () => (menuOpen.value = false))
watch(
  () => (session.status === 'signed_in' ? session.me?.id ?? null : null),
  (userId) => void dev.loadAvailability(userId),
  { immediate: true }
)
</script>

<template>
  <q-layout view="hHh lpR fFf" class="admin-layout">
    <q-header class="bg-primary text-white">
      <ImpersonationBanner />
      <q-toolbar>
        <button type="button" class="admin-menu-toggle" data-test="admin-menu-toggle" :aria-label="t(menuOpen ? 'adminNav.closeMenu' : 'adminNav.openMenu')" :aria-expanded="menuOpen ? 'true' : 'false'" aria-controls="admin-nav" @click="menuOpen = !menuOpen">
          <q-icon :name="menuOpen ? 'close' : 'menu'" size="24px" />
        </button>
        <q-toolbar-title class="layout-title" data-test="layout-title">{{ title }}</q-toolbar-title>
        <NewOrderAlertsHeader />
        <LocaleSwitch v-if="!localeInMenu" />
        <router-link to="/staff/profile" class="layout-profile-link" data-test="staff-profile-link" :aria-label="t('staffProfile.open')">
          <q-icon name="account_circle" size="24px" />
        </router-link>
        <SignOutButton class="q-ml-sm" :compact="compactHeader" />
      </q-toolbar>
    </q-header>
    <q-page-container>
      <div class="admin-shell">
        <div v-if="menuOpen" class="admin-nav-backdrop" data-test="admin-menu-backdrop" @click="menuOpen = false" />
        <nav id="admin-nav" class="admin-nav" :class="{ 'admin-nav--open': menuOpen }" :aria-label="t('adminNav.label')" data-test="admin-nav" @keydown.esc="menuOpen = false">
          <section v-for="section in sections" :key="section.group" class="admin-nav__section" :data-test="`nav-group-${section.group}`">
            <h2 class="admin-nav__heading">{{ t(section.labelKey) }}</h2>
            <router-link
              v-for="item in section.items"
              :key="item.name"
              :to="item.to"
              class="admin-nav__item"
              exact-active-class="admin-nav__item--active"
              :data-test="`nav-${item.name}`"
              @click="menuOpen = false"
            >
              <q-icon :name="item.icon" size="20px" />
              <span>{{ t(item.labelKey) }}</span>
            </router-link>
          </section>
          <div class="admin-nav__foot">
            <LocaleSwitch v-if="localeInMenu" class="admin-nav__locale" />
            <router-link to="/staff/profile" class="admin-nav__extra" data-test="nav-profile" @click="menuOpen = false">
              <q-icon name="account_circle" size="20px" />
              <span>{{ t('staffProfile.open') }}</span>
            </router-link>
          </div>
        </nav>
        <main class="admin-shell__content">
          <router-view />
        </main>
      </div>
    </q-page-container>
  </q-layout>
</template>

<style scoped>
.admin-layout :deep(.q-toolbar) { min-height: 52px; padding: 0 var(--space-2); gap: var(--space-1); }
.layout-title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--text-lg); font-weight: 700; }
.layout-profile-link { display: inline-flex; align-items: center; justify-content: center; min-width: var(--touch); min-height: var(--touch); color: var(--ink-inverse); border-radius: var(--radius-pill); }
.layout-profile-link:focus-visible { outline: 2px solid var(--ink-inverse); }
.admin-menu-toggle { display: none; flex: none; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); padding: 0; border: 0; border-radius: var(--radius-pill); background: transparent; color: var(--ink-inverse); cursor: pointer; }
.admin-menu-toggle:focus-visible { outline: 2px solid var(--ink-inverse); }
.admin-shell { display: flex; align-items: stretch; min-height: 100%; background: var(--ground); }
.admin-nav {
  flex: 0 0 232px;
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-3);
  background: var(--surface);
  border-right: 1px solid var(--line);
}
.admin-nav__section { display: flex; flex-direction: column; gap: 2px; }
.admin-nav__heading { margin: 0; padding: 0 var(--space-3) var(--space-1); color: var(--ink-2); font-size: var(--text-xs); font-weight: 700; line-height: 16px; letter-spacing: 0.04em; text-transform: uppercase; }
.admin-nav__item, .admin-nav__extra {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-height: 44px;
  padding: 0 var(--space-3);
  border-radius: var(--radius-md);
  color: var(--ink);
  font-size: var(--text-sm);
  text-decoration: none;
}
.admin-nav__item:hover { background: var(--surface-2); }
.admin-nav__item--active { background: var(--primary-tint); color: var(--primary); font-weight: 600; }
.admin-shell__content { flex: 1 1 auto; min-width: 0; }
.admin-nav-backdrop { display: none; }
.admin-nav__foot { display: none; flex-direction: column; gap: var(--space-2); padding-top: var(--space-3); border-top: 1px solid var(--line); }
.admin-nav__locale { align-self: flex-start; margin-left: var(--space-2); background: var(--primary); }
@media (max-width: 1023px) {
  .admin-menu-toggle { display: inline-flex; }
  .admin-nav {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 3000;
    width: min(300px, 84vw);
    padding-top: calc(var(--space-4) + env(safe-area-inset-top, 0px));
    padding-bottom: calc(var(--space-4) + env(safe-area-inset-bottom, 0px));
    overflow-y: auto;
    overscroll-behavior: contain;
    box-shadow: var(--shadow-2);
    visibility: hidden;
    transform: translateX(-100%);
    transition: transform 0.18s ease, visibility 0.18s;
  }
  .admin-nav--open { visibility: visible; transform: none; }
  .admin-nav__item, .admin-nav__extra { min-height: var(--touch); font-size: var(--text-md); }
  .admin-nav-backdrop { display: block; position: fixed; inset: 0; z-index: 2999; background: color-mix(in srgb, var(--ink) 40%, transparent); }
}
@media (max-width: 599px) {
  .layout-profile-link { display: none; }
  .admin-nav__foot { display: flex; }
}
</style>
