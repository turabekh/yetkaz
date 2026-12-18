<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import LocaleToggle from '../base/LocaleToggle.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'
import { useSessionStore } from '../../core/stores/session'
import { accountPath, customerSignInPath, isCustomer } from '../../core/auth/access'
import { translateErrorCode } from '../../core/i18n/errors'
import * as telegram from '../../core/telegram'
import { useBrandName } from '../base/useBrandName'
import { useBrandStore } from '../../core/stores/brand'
import CartBar from './cart/CartBar.vue'
import InstallBanner from './InstallBanner.vue'
import ActiveOrderBanner from './orders/ActiveOrderBanner.vue'
import CustomerTabBar from './CustomerTabBar.vue'
import { useCartStore } from '../../core/stores/cart'
import { useBuyAgainStore } from '../../core/stores/buyAgain'
import { cartOwner } from '../../core/domain/cart'

useSurfaceLocale('customer')
const { t } = useI18n()
const session = useSessionStore()
const route = useRoute()
const router = useRouter()
const brandName = useBrandName()
const brand = useBrandStore()
const title = computed(() => t('layout.title', { app: brandName.value, section: t('customer.title') }))
const signedInCustomer = computed(() => isCustomer(session.roles))
const inTelegram = telegram.isInTelegram()
const colorScheme = ref<telegram.ColorScheme | null>(null)
const surfaceVars = ref<Record<string, string>>({})
const telegramErrorText = computed(() =>
  session.telegramError ? t('telegram.signInFailed', { reason: translateErrorCode(t, session.telegramError) }) : ''
)
const tabBarRoutes = new Set(['customer-home', 'customer-category', 'customer-product', 'customer-search', 'customer-orders', 'customer-order', 'customer-account', 'customer-sign-in', 'customer-register', 'customer-cart', 'customer-addresses', 'customer-share'])
const showTabBar = computed(() => tabBarRoutes.has(String(route.name)))
const showBack = computed(() => !inTelegram && route.name !== 'customer-home')
const cleanups: (() => void)[] = []
const cart = useCartStore()
const buyAgain = useBuyAgainStore()

watch(
  () => cartOwner(session.status, session.me?.id ?? null, session.roles),
  (owner) => {
    void cart.syncOwner(owner)
    void buyAgain.syncOwner(owner)
  },
  { immediate: true }
)

function hasPreviousPage(): boolean {
  const state: unknown = window.history.state
  return typeof state === 'object' && state !== null && typeof (state as { back?: unknown }).back === 'string'
}

function goBack() {
  if (hasPreviousPage()) router.back()
  else void router.push({ name: 'customer-home' })
}

async function signInWithTelegram() {
  await session.ensureLoaded()
  const initData = telegram.initData()
  if (initData && session.status !== 'signed_in') await session.signInWithTelegram(initData)
}

onMounted(() => {
  if (!inTelegram) {
    void session.ensureLoaded()
    return
  }
  telegram.ready()
  telegram.expand()
  cleanups.push(
    telegram.onThemeChange((value) => {
      colorScheme.value = value.colorScheme
      surfaceVars.value = { ...surfaceVars.value, ...telegram.themeCssVars(value) }
    }),
    telegram.onSafeAreaChange((value) => {
      surfaceVars.value = { ...surfaceVars.value, ...telegram.insetCssVars(value) }
    })
  )
  telegram.backButton.onClick(goBack)
  cleanups.push(() => {
    telegram.backButton.offClick(goBack)
    telegram.backButton.hide()
  })
  void signInWithTelegram()
})

watch(
  () => route.name,
  (name) => {
    if (!inTelegram) return
    if (name === 'customer-home') telegram.backButton.hide()
    else telegram.backButton.show()
  },
  { immediate: true }
)

onUnmounted(() => {
  for (const cleanup of cleanups.splice(0)) cleanup()
})
</script>

<template>
  <q-layout
    view="hHh lpR fFf"
    class="customer-surface"
    :class="{ 'customer-surface--telegram': inTelegram, 'customer-surface--tabs': showTabBar }"
    :data-theme="colorScheme ?? undefined"
    :style="surfaceVars"
    data-test="customer-surface"
  >
    <q-header v-if="!inTelegram" class="bg-primary text-white">
      <ImpersonationBanner />
      <q-toolbar>
        <button v-if="showBack" type="button" class="customer-header__back" data-test="browser-back" :aria-label="t('catalog.back')" @click="goBack">
          <q-icon name="o_arrow_back" size="24px" />
        </button>
        <q-toolbar-title data-test="layout-title"><router-link to="/" data-test="layout-home-link" class="customer-header__home" :title="t('auth.home')"><img v-if="brand.logo" :src="brand.logo.s64" alt="" class="customer-header__logo" data-test="brand-logo"><span>{{ title }}</span></router-link></q-toolbar-title>
        <LocaleToggle />
        <router-link v-if="!showTabBar && signedInCustomer" data-test="profile-link" class="customer-header__link" :to="accountPath" :aria-label="t('account.profile')">
          <q-icon name="account_circle" size="24px" />
          <span>{{ t('account.profile') }}</span>
        </router-link>
        <router-link v-else-if="!showTabBar && session.status === 'signed_out'" data-test="sign-in-link" class="customer-header__link" :to="customerSignInPath">
          <q-icon name="login" size="24px" />
          <span>{{ t('account.signIn') }}</span>
        </router-link>
      </q-toolbar>
    </q-header>
    <q-page-container>
      <p v-if="inTelegram && session.pending && !session.telegramError" class="customer-telegram-note" role="status" data-test="telegram-signing-in">
        {{ t('telegram.signingIn') }}
      </p>
      <div v-if="telegramErrorText" class="customer-telegram-note customer-telegram-note--error" role="alert" data-test="telegram-error">
        <q-icon name="error_outline" size="20px" />
        <span>{{ telegramErrorText }}</span>
        <router-link data-test="telegram-phone-link" class="customer-telegram-note__link" :to="customerSignInPath">{{ t('telegram.usePhone') }}</router-link>
      </div>
      <ActiveOrderBanner />
      <InstallBanner v-if="route.name === 'customer-home'" />
      <router-view />
      <CartBar />
      <CustomerTabBar v-if="showTabBar" />
    </q-page-container>
  </q-layout>
</template>

<style scoped>
.customer-surface--tabs { --bottom-nav-offset: calc(var(--tab-bar-height) + max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px))); }
.customer-surface :deep(.q-toolbar) { min-height: 52px; padding: 0 var(--space-2) 0 var(--space-3); gap: var(--space-1); }
.customer-surface :deep(.q-toolbar__title) { min-width: 0; padding: 0 var(--space-2) 0 0; font-size: var(--text-lg); font-weight: 700; }
@media (max-width: 420px) {
  .customer-header__link span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  .customer-header__link { justify-content: center; width: var(--touch); margin-left: 0; padding: 0; }
}
.customer-surface--telegram {
  padding: var(--tg-inset-top, 0) var(--tg-inset-right, 0) var(--tg-inset-bottom, 0) var(--tg-inset-left, 0);
}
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
.customer-header__logo { width: 32px; height: 32px; border-radius: var(--radius-sm); object-fit: cover; background: var(--surface); flex: none; }
.customer-header__home { display: inline-flex; align-items: center; gap: var(--space-2); max-width: 100%; vertical-align: middle; color: inherit; text-decoration: none; border-radius: var(--radius-sm); }
.customer-header__home:hover { text-decoration: underline; }
.customer-header__home:focus-visible { outline: 2px solid var(--ink-inverse); outline-offset: 2px; }
.customer-header__back {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--touch);
  height: var(--touch);
  margin-right: var(--space-1);
  padding: 0;
  border: 0;
  border-radius: var(--radius-pill);
  background: transparent;
  color: var(--ink-inverse);
  cursor: pointer;
}
.customer-header__back:focus-visible { outline: 2px solid var(--ink-inverse); }
.customer-header__link:focus-visible { outline: 2px solid var(--ink-inverse); }
.customer-telegram-note {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: var(--space-3);
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--ink);
}
.customer-telegram-note--error { color: var(--danger); }
.customer-telegram-note__link {
  display: inline-flex;
  align-items: center;
  min-height: var(--touch);
  color: var(--primary);
  font-weight: 600;
}
</style>
