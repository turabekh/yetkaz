<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useBrandName } from '../base/useBrandName'
import { useQuasar } from 'quasar'
import { useRoute } from 'vue-router'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import SignOutButton from '../base/SignOutButton.vue'
import NewOrderAlertsHeader from './alerts/NewOrderAlertsHeader.vue'
import StaffChatInbox from '../chat/StaffChatInbox.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'
import { courierRoles, hasAnyRole, operationsRoles, pickRoles, sellRoles } from '../../core/auth/access'
import { useSessionStore } from '../../core/stores/session'
import { useVoiceStore } from '../../core/stores/voice'
import { startPolling } from '../../core/domain/operations'
import { voicePollMs } from '../../core/domain/voice'

useSurfaceLocale('staff')
const { t } = useI18n()
const $q = useQuasar()
const menuMode = computed(() => $q.screen.width > 0 && $q.screen.width < 600)
const menuOpen = ref(false)
const session = useSessionStore()
const brandName = useBrandName()
const title = computed(() => t('layout.title', { app: brandName.value, section: t('staff.title') }))
const titleApp = computed(() => (title.value.startsWith(brandName.value) ? brandName.value : title.value))
const titleSection = computed(() => title.value.slice(titleApp.value.length))
const canSell = computed(() => hasAnyRole(session.roles ?? null, sellRoles))
const canPick = computed(() => hasAnyRole(session.roles ?? null, pickRoles))
const canDeliver = computed(() => hasAnyRole(session.roles ?? null, courierRoles))
const canOperate = computed(() => hasAnyRole(session.roles ?? null, operationsRoles))
const voice = useVoiceStore()
const route = useRoute()
watch(() => route.fullPath, () => (menuOpen.value = false))
const badgePolls = computed(() => canOperate.value && route.path !== '/staff/voice')
let stopBadge: (() => void) | null = null

function watchBadge(on: boolean) {
  stopBadge?.()
  stopBadge = null
  if (!on) return
  void voice.refreshCount()
  stopBadge = startPolling(() => voice.refreshCount(), voicePollMs)
}

onMounted(() => watchBadge(badgePolls.value))
watch(badgePolls, (on) => watchBadge(on))
onBeforeUnmount(() => watchBadge(false))
const navItems = computed(() =>
  [
    { to: '/staff', icon: 'home', label: t('staffNav.home'), test: 'nav-home', show: true },
    { to: '/staff/picking', icon: 'checklist', label: t('staffNav.picking'), test: 'nav-picking', show: canPick.value },
    { to: '/staff/courier', icon: 'local_shipping', label: t('staffNav.courier'), test: 'nav-courier', show: canDeliver.value },
    { to: '/staff/operations', icon: 'view_kanban', label: t('staffNav.operations'), test: 'nav-operations', show: canOperate.value },
    { to: '/staff/voice', icon: 'record_voice_over', label: t('staffNav.voice'), test: 'nav-voice', show: canOperate.value, badge: voice.count },
    { to: '/staff/quick-sell', icon: 'point_of_sale', label: t('staffNav.quickSell'), test: 'nav-quick-sell', show: canSell.value },
    { to: '/staff/pos', icon: 'storefront', label: t('staffNav.pos'), test: 'nav-pos', show: canSell.value },
    { to: '/staff/sales', icon: 'receipt_long', label: t('staffNav.sales'), test: 'nav-sales', show: canSell.value }
  ].filter((item) => item.show)
)
</script>

<template>
  <q-layout view="hHh lpR fFf" class="staff-layout">
    <q-header class="bg-primary text-white">
      <ImpersonationBanner />
      <q-toolbar>
        <button type="button" class="staff-menu-toggle" data-test="staff-menu-toggle" :aria-label="t(menuOpen ? 'adminNav.closeMenu' : 'adminNav.openMenu')" :aria-expanded="menuOpen ? 'true' : 'false'" aria-controls="staff-nav" @click="menuOpen = !menuOpen">
          <q-icon :name="menuOpen ? 'close' : 'menu'" size="24px" />
          <span v-if="voice.count && !menuOpen" class="staff-menu-toggle__dot" />
        </button>
        <q-toolbar-title class="layout-title" data-test="layout-title">{{ titleApp }}<span class="layout-title__section">{{ titleSection }}</span></q-toolbar-title>
        <NewOrderAlertsHeader />
        <StaffChatInbox />
        <LocaleSwitch v-if="!menuMode" />
        <router-link to="/staff/profile" class="layout-profile-link" data-test="staff-profile-link" :aria-label="t('staffProfile.open')">
          <q-icon name="account_circle" size="24px" />
        </router-link>
        <SignOutButton v-if="!menuMode" class="q-ml-sm" />
      </q-toolbar>
      <div v-if="menuOpen" class="staff-nav-backdrop" data-test="staff-menu-backdrop" @click="menuOpen = false" />
      <nav id="staff-nav" class="staff-nav" :class="{ 'staff-nav--open': menuOpen }" :aria-label="t('staffHome.label')" data-test="staff-nav" @keydown.esc="menuOpen = false">
        <router-link v-for="item in navItems" :key="item.to" :to="item.to" class="staff-nav__link" :data-test="item.test" @click="menuOpen = false">
          <q-icon :name="item.icon" size="22px" />
          <span class="staff-nav__label">{{ item.label }}</span>
          <span v-if="item.badge" class="staff-nav__badge" :aria-label="t('staffNav.voiceBadge', { n: item.badge })" data-test="nav-voice-badge">{{ item.badge }}</span>
        </router-link>
        <div v-if="menuMode" class="staff-nav__foot">
          <LocaleSwitch class="staff-nav__locale" />
          <router-link to="/staff/profile" class="staff-nav__link" data-test="nav-profile" @click="menuOpen = false">
            <q-icon name="account_circle" size="22px" />
            <span class="staff-nav__label">{{ t('staffProfile.open') }}</span>
          </router-link>
          <SignOutButton class="staff-nav__signout" block />
        </div>
      </nav>
    </q-header>
    <q-page-container>
      <router-view />
    </q-page-container>
  </q-layout>
</template>

<style scoped>
.staff-layout :deep(.q-toolbar) { min-height: 52px; padding: 0 var(--space-2) 0 var(--space-3); gap: var(--space-1); }
.layout-title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--text-lg); font-weight: 700; }
.layout-profile-link { display: inline-flex; align-items: center; justify-content: center; min-width: var(--touch); min-height: var(--touch); color: var(--ink-inverse); border-radius: var(--radius-pill); }
.layout-profile-link:focus-visible { outline: 2px solid var(--ink-inverse); }
.staff-nav { display: flex; gap: 2px; padding: 0 var(--space-1) var(--space-1); overflow-x: auto; max-width: 100vw; scrollbar-width: none; }
.staff-nav::-webkit-scrollbar { display: none; }
.staff-nav__link {
  position: relative; flex: 1 0 auto; min-width: 68px; min-height: 52px; padding: var(--space-1) var(--space-2); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px;
  color: inherit; text-decoration: none; font-size: var(--text-xs); line-height: 14px; white-space: nowrap; border-radius: var(--radius-sm);
}
.staff-nav__badge { position: absolute; top: 2px; right: 6px; min-width: 20px; height: 20px; padding: 0 var(--space-1); border-radius: var(--radius-pill); background: var(--ink-inverse); color: var(--primary); font-size: var(--text-xs); font-weight: 800; display: inline-flex; align-items: center; justify-content: center; }
.staff-nav__link.router-link-exact-active { background: var(--primary-tint); color: var(--primary); font-weight: 600; }
.staff-menu-toggle { position: relative; display: none; flex: none; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); padding: 0; border: 0; border-radius: var(--radius-pill); background: transparent; color: var(--ink-inverse); cursor: pointer; }
.staff-menu-toggle:focus-visible { outline: 2px solid var(--ink-inverse); }
.staff-menu-toggle__dot { position: absolute; top: 10px; right: 10px; width: 10px; height: 10px; border-radius: var(--radius-pill); background: var(--attention); border: 2px solid var(--primary); }
.staff-nav-backdrop { display: none; }
.staff-nav__signout { margin-top: var(--space-4); }
.staff-nav__foot { display: flex; flex-direction: column; gap: var(--space-2); margin-top: auto; padding-top: var(--space-3); border-top: 1px solid var(--line); }
.staff-nav__locale { align-self: flex-start; margin-left: var(--space-2); background: var(--primary); }
@media (max-width: 599px) {
  .staff-layout :deep(.q-toolbar) { padding: 0 var(--space-2); }
  .staff-menu-toggle { display: inline-flex; }
  .layout-profile-link { display: none; }
  .staff-nav {
    position: fixed; top: 0; bottom: 0; left: 0; z-index: 3000; width: min(300px, 84vw); max-width: none; flex-direction: column; gap: 2px;
    padding: calc(var(--space-4) + env(safe-area-inset-top, 0px)) var(--space-3) calc(var(--space-4) + env(safe-area-inset-bottom, 0px));
    overflow-y: auto; overscroll-behavior: contain; background: var(--surface); color: var(--ink); box-shadow: var(--shadow-2);
    visibility: hidden; transform: translateX(-100%); transition: transform 0.18s ease, visibility 0.18s;
  }
  .staff-nav--open { visibility: visible; transform: none; }
  .staff-nav__link { flex: none; flex-direction: row; justify-content: flex-start; gap: var(--space-3); min-height: var(--touch); padding: 0 var(--space-3); font-size: var(--text-md); line-height: 1.25; border-radius: var(--radius-md); }
  .staff-nav__badge { position: static; margin-left: auto; background: var(--primary); color: var(--ink-inverse); }
  .staff-nav-backdrop { display: block; position: fixed; inset: 0; z-index: 2999; background: color-mix(in srgb, var(--ink) 40%, transparent); }
}
@media (max-width: 479px) {
  .layout-title__section { display: none; }
  .layout-title { flex: 1 0 auto; }
  .layout-profile-link { min-width: 40px; }
  .staff-layout :deep(.q-toolbar) > .q-ml-sm { margin-left: 0; }
}
</style>
