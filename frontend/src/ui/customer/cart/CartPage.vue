<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import ProductPhoto from '../../base/ProductPhoto.vue'
import StatusPill from '../../base/StatusPill.vue'
import CartControl from './CartControl.vue'
import CartDelivery from './CartDelivery.vue'
import type { CartLine } from '../../../core/api/cart'
import { localName } from '../../../core/domain/catalog'
import { formatMoney } from '../../../core/domain/money'
import { canCheckout as checkoutAllowed } from '../../../core/domain/delivery'
import { cartSignature, orderingEnabledOf } from '../../../core/domain/orders'
import { unitKey } from '../../../core/domain/cart'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useCartStore } from '../../../core/stores/cart'
import { useCartDeliveryStore } from '../../../core/stores/cartDelivery'
import { useCheckoutStore } from '../../../core/stores/checkout'
import { checkoutPath } from '../../../core/auth/access'
import * as telegram from '../../../core/telegram'

const { t, locale } = useI18n()
const cart = useCartStore()
const delivery = useCartDeliveryStore()
const checkout = useCheckoutStore()
const cartReady = computed(() => cart.state === 'ready' && cart.view.count > 0 && cart.view.unavailable_count === 0)
const canCheckout = computed(() => checkoutAllowed(cartReady.value, delivery, orderingEnabledOf(checkout.options)))
const useMainButton = telegram.hasMainButton()
const router = useRouter()
let lease: telegram.MainButtonLease | null = null

function goCheckout() {
  if (canCheckout.value) void router.push(checkoutPath)
}

const askClear = ref(false)

async function clearCart() {
  await cart.clear()
  askClear.value = false
}

function goHome() {
  void router.push({ name: 'customer-home' })
}

function name(line: CartLine): string {
  return localName(line, locale.value)
}

function perUnit(line: CartLine): string {
  return t('cart.perUnit', { price: formatMoney(line.price, t('money.unit')), unit: t(unitKey(line.unit)) })
}

onMounted(() => {
  if (useMainButton) lease = telegram.showMainButton({ text: t('cart.checkoutMain'), enabled: canCheckout.value }, goCheckout)
})

watch(() => cartSignature(cart.server.lines), (signature) => checkout.cartChanged(signature))

watch(canCheckout, (enabled) => lease?.update({ text: t('cart.checkoutMain'), enabled }))

onBeforeUnmount(() => lease?.release())
</script>

<template>
  <q-page class="cart">
    <div class="cart__head">
      <h1 class="cart__title" data-test="cart-title">{{ t('cart.title') }}</h1>
      <button v-if="cart.view.count > 0 && !askClear" type="button" class="cart__remove" :aria-label="t('cart.clear')" :title="t('cart.clear')" data-test="cart-clear" @click="askClear = true">
        <q-icon name="o_delete_sweep" size="22px" />
      </button>
    </div>
    <div v-if="askClear && cart.view.count > 0" class="cart__ask" role="alertdialog" :aria-label="t('cart.clear')" data-test="cart-clear-ask">
      <span>{{ t('cart.clearAsk') }}</span>
      <div class="cart__ask-buttons">
        <AppButton variant="quiet" :label="t('cart.clearNo')" :disabled="cart.clearing" data-test="cart-clear-no" @click="askClear = false" />
        <AppButton variant="danger" :label="t('cart.clearYes')" :loading="cart.clearing" :disabled="cart.clearing" data-test="cart-clear-yes" @click="clearCart" />
      </div>
    </div>
    <p v-if="cart.state === 'loading' && cart.view.count === 0" class="cart__status" role="status" data-test="cart-loading">
      <q-spinner size="20px" />
      <span>{{ t('cart.loading') }}</span>
    </p>
    <div v-else-if="cart.state === 'error' && cart.view.count === 0" class="cart__status cart__status--error" role="alert" data-test="cart-load-error">
      <span>{{ t('cart.loadError') }}</span>
      <AppButton variant="secondary" :label="t('cart.retry')" data-test="cart-retry" @click="cart.load()" />
    </div>
    <EmptyState v-else-if="cart.view.count === 0" icon="o_shopping_basket" :text="t('cart.empty')" :action-label="t('cart.goShopping')" data-test="cart-empty" @action="goHome" />
    <template v-else>
      <p v-if="cart.errorCode" class="cart__status cart__status--error" role="alert" data-test="cart-error">{{ translateErrorCode(t, cart.errorCode) }}</p>
      <ul class="cart__lines" data-test="cart-lines">
        <li v-for="line in cart.view.lines" :key="line.product_id" class="cart__line" :class="{ 'cart__line--flagged': line.flag, 'cart__line--problem': checkout.problemLines.includes(line.product_id) }" data-test="cart-line">
          <ProductPhoto :photo="line.photo" :alt="name(line)" class="cart__photo" />
          <div class="cart__info">
            <span class="cart__name" data-test="cart-line-name">{{ name(line) }}</span>
            <span class="cart__price" data-test="cart-line-price">{{ perUnit(line) }}</span>
            <StatusPill v-if="!line.flag && checkout.problemLines.includes(line.product_id)" tone="danger" icon="o_report" :label="t('checkout.problemLine')" data-test="cart-line-problem" />
            <StatusPill v-if="line.flag" tone="danger" icon="o_block" :label="t('cart.unavailable')" data-test="cart-line-flag" />
            <MoneyText v-else :amount="line.line_total" size="sm" class="cart__total" data-test="cart-line-total" />
          </div>
          <button v-if="line.flag" type="button" class="cart__remove" :aria-label="t('cart.remove')" data-test="cart-line-remove" @click="cart.remove(line)">
            <q-icon name="o_delete" size="22px" />
          </button>
          <CartControl v-else :product="line" />
        </li>
      </ul>
      <p v-if="cart.view.unavailable_count > 0" class="cart__note" data-test="cart-unavailable-note">{{ t('cart.unavailableNote') }}</p>
      <div class="cart__subtotal" data-test="cart-subtotal">
        <span>{{ t('cart.subtotal') }}</span>
        <MoneyText :amount="cart.view.subtotal" size="lg" />
      </div>
      <CartDelivery />
      <div v-if="!useMainButton" class="cart__bar">
        <AppButton size="lg" block :disabled="!canCheckout" :label="t('cart.checkout')" data-test="checkout" @click="goCheckout" />
      </div>
    </template>
  </q-page>
</template>

<style scoped>
.cart { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); padding-bottom: calc(var(--touch-lg) + var(--space-6) * 2); }
.cart__head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); min-height: var(--touch); }
.cart__ask { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--danger); border-radius: var(--radius-lg); background: var(--surface); font-weight: 600; }
.cart__ask-buttons { display: flex; justify-content: flex-end; gap: var(--space-2); }
.cart__title { margin: 0; font-size: var(--text-2xl); font-weight: 800; line-height: 32px; }
.cart__status { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.cart__status--error { color: var(--danger); }
.cart__lines { display: flex; flex-direction: column; margin: 0; padding: 0 var(--space-3); list-style: none; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.cart__line { display: flex; align-items: center; gap: var(--space-3); min-height: 60px; padding: var(--space-2) 0; border-bottom: 1px solid var(--line); }
.cart__line:last-child { border-bottom: 0; }
.cart__line--problem { box-shadow: inset 3px 0 0 var(--danger); }
.cart__photo { flex: 0 0 48px; width: 48px; }
.cart__info { display: flex; flex-direction: column; flex: 1 1 auto; min-width: 0; gap: var(--space-1); }
.cart__name { font-size: var(--text-md); font-weight: 600; line-height: 20px; }
.cart__line--flagged .cart__name { color: var(--ink-2); }
.cart__price { font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); font-variant-numeric: tabular-nums; }
.cart__total { font-weight: 700; }
.cart__remove { display: inline-flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); padding: 0; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface); color: var(--danger); cursor: pointer; }
.cart__note { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.cart__subtotal { display: flex; align-items: center; justify-content: space-between; font-weight: 700; }
.cart__bar { position: fixed; left: 0; right: 0; bottom: 0; display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-3) var(--space-4) calc(var(--space-3) + max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px))); background: var(--surface); border-top: 1px solid var(--line); box-shadow: var(--shadow-2); }
@media (max-width: 480px) {
  .cart__line { display: grid; grid-template-columns: 48px minmax(0, 1fr) auto; column-gap: var(--space-3); row-gap: 2px; align-items: center; padding: var(--space-3) 0; }
  .cart__photo { grid-column: 1; grid-row: 1 / span 2; align-self: start; }
  .cart__info { display: contents; }
  .cart__name { grid-column: 2 / 4; grid-row: 1; }
  .cart__price { grid-column: 2 / 4; grid-row: 2; white-space: nowrap; }
  .cart__total, .cart__info :deep(.status-pill) { grid-column: 1 / 3; grid-row: 3; justify-self: start; white-space: nowrap; }
  .cart__line > :deep(.cart-control), .cart__remove { grid-column: 3; grid-row: 3; }
}
</style>
