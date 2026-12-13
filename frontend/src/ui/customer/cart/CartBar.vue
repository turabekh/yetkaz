<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import MoneyText from '../../base/MoneyText.vue'
import { useCartStore } from '../../../core/stores/cart'
import { formatMoney } from '../../../core/domain/money'
import * as telegram from '../../../core/telegram'

const browseRoutes = new Set(['customer-home', 'customer-category', 'customer-product', 'customer-search'])

const { t } = useI18n()
const cart = useCartStore()
const route = useRoute()
const router = useRouter()
const useMainButton = telegram.hasMainButton()
const visible = computed(() => cart.enabled && cart.view.count > 0 && browseRoutes.has(String(route.name)))
const barText = computed(() => t('cart.bar', { n: cart.view.count }, cart.view.count))
const mainText = computed(() => t('cart.mainButton', { bar: barText.value, total: formatMoney(cart.view.subtotal, t('money.unit')) }))
let lease: telegram.MainButtonLease | null = null

function openCart() {
  void router.push({ name: 'customer-cart' })
}

watch(
  [visible, mainText],
  ([show, text]) => {
    if (!useMainButton) return
    lease?.release()
    lease = show ? telegram.showMainButton({ text, enabled: true }, openCart) : null
  },
  { immediate: true }
)

onBeforeUnmount(() => lease?.release())
</script>

<template>
  <div v-if="visible && !useMainButton" class="cart-bar-spacer" aria-hidden="true" data-test="cart-bar-spacer" />
  <div v-if="visible && !useMainButton" class="cart-bar" data-test="cart-bar">
    <router-link :to="{ name: 'customer-cart' }" class="cart-bar__link" :aria-label="t('cart.open')" data-test="cart-bar-link">
      <span class="cart-bar__count">
        <q-icon name="o_shopping_basket" size="20px" />
        <span data-test="cart-bar-count">{{ barText }}</span>
      </span>
      <MoneyText :amount="cart.view.subtotal" size="lg" class="cart-bar__total" data-test="cart-bar-total" />
    </router-link>
  </div>
</template>

<style scoped>
.cart-bar-spacer { height: calc(var(--touch-lg) + var(--space-3) * 2 + max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px))); }
.cart-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: var(--bottom-nav-offset, 0px);
  z-index: 10;
  padding: var(--space-3) var(--space-4) calc(var(--space-3) + max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px)));
}
.cart-bar__link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: var(--touch-lg);
  padding: 0 var(--space-4);
  border-radius: var(--radius-md);
  background: var(--ink);
  color: var(--ink-inverse);
  text-decoration: none;
  box-shadow: var(--shadow-2);
}
.cart-bar__link:focus-visible { outline: 2px solid var(--primary); }
.cart-bar__count { display: inline-flex; align-items: center; gap: var(--space-2); font-size: var(--text-md); font-weight: 700; }
.cart-bar__total { font-weight: 800; font-variant-numeric: tabular-nums; }
</style>
