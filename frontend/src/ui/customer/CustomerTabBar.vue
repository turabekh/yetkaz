<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { accountPath, customerSignInPath, isCustomer, ordersListPath } from '../../core/auth/access'
import { useCartStore } from '../../core/stores/cart'
import { useSessionStore } from '../../core/stores/session'

const { t } = useI18n()
const route = useRoute()
const session = useSessionStore()
const cart = useCartStore()
const signedIn = computed(() => isCustomer(session.roles))
const tabs = computed(() => [
  { key: 'home', to: '/', icon: 'o_home', label: t('customerNav.home'), active: route.name === 'customer-home' || route.name === 'customer-category' || route.name === 'customer-product', badge: 0 },
  { key: 'search', to: '/search', icon: 'o_search', label: t('customerNav.search'), active: route.name === 'customer-search', badge: 0 },
  { key: 'cart', to: '/cart', icon: 'o_shopping_basket', label: t('customerNav.cart'), active: route.name === 'customer-cart', badge: cart.enabled ? cart.view.count : 0 },
  { key: 'orders', to: signedIn.value ? ordersListPath : customerSignInPath, icon: 'o_receipt_long', label: t('customerNav.orders'), active: route.name === 'customer-orders' || route.name === 'customer-order', badge: 0 },
  signedIn.value
    ? { key: 'profile', to: accountPath, icon: 'o_account_circle', label: t('customerNav.profile'), active: route.name === 'customer-account', badge: 0 }
    : { key: 'profile', to: customerSignInPath, icon: 'o_login', label: t('customerNav.signIn'), active: route.name === 'customer-sign-in' || route.name === 'customer-register', badge: 0 }
])
</script>

<template>
  <div class="tab-bar-spacer" aria-hidden="true" />
  <nav class="tab-bar" :aria-label="t('customerNav.label')" data-test="customer-tab-bar">
    <router-link v-for="tab in tabs" :key="tab.key" :to="tab.to" class="tab-bar__tab" :class="{ 'tab-bar__tab--active': tab.active }" :aria-current="tab.active ? 'page' : undefined" :data-test="`tab-${tab.key}`">
      <span class="tab-bar__icon">
        <q-icon :name="tab.icon" size="24px" />
        <span v-if="tab.badge" class="tab-bar__badge" data-test="tab-cart-badge">{{ tab.badge }}</span>
      </span>
      <span class="tab-bar__label">{{ tab.label }}</span>
    </router-link>
  </nav>
</template>

<style scoped>
.tab-bar-spacer { height: calc(var(--tab-bar-height) + max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px))); }
.tab-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 9;
  display: flex;
  height: calc(var(--tab-bar-height) + max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px)));
  padding-bottom: max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--line);
  background: var(--surface);
}
.tab-bar__tab {
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  color: var(--ink-2);
  text-decoration: none;
}
.tab-bar__tab--active { color: var(--primary); font-weight: 700; }
.tab-bar__tab:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
.tab-bar__icon { position: relative; display: inline-flex; }
.tab-bar__badge {
  position: absolute;
  top: -4px;
  right: -12px;
  min-width: 18px;
  height: 18px;
  padding: 0 var(--space-1);
  border-radius: var(--radius-pill);
  background: var(--primary);
  color: var(--ink-inverse);
  font-size: var(--text-xs);
  font-weight: 800;
  line-height: 18px;
  text-align: center;
}
.tab-bar__label { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--text-xs); line-height: 14px; }
</style>
