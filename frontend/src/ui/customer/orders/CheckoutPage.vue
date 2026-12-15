<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { formatMoney } from '../../../core/domain/money'
import { actionFor, belowMinimum, cartSignature, orderingEnabledOf, paymentMethodsOf, substitutionPolicies } from '../../../core/domain/orders'
import type { PaymentMethod } from '../../../core/api/orders'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useCartStore } from '../../../core/stores/cart'
import { useCartDeliveryStore } from '../../../core/stores/cartDelivery'
import { useCheckoutStore } from '../../../core/stores/checkout'
import { useClickPayStore } from '../../../core/stores/clickPay'
import { usePaymePayStore } from '../../../core/stores/paymePay'
import { useOrdersStore } from '../../../core/stores/orders'
import * as telegram from '../../../core/telegram'
import { useAddressOwner } from '../address/useAddressOwner'
import { prepaymentRequired } from '../../../core/domain/yandex'

const { t } = useI18n()
const router = useRouter()
const checkout = useCheckoutStore()
const cart = useCartStore()
const delivery = useCartDeliveryStore()
const orders = useOrdersStore()
const clickPay = useClickPayStore()
const paymePay = usePaymePayStore()
const { addresses, owner } = useAddressOwner()
const useMainButton = telegram.hasMainButton()
let lease: telegram.MainButtonLease | null = null

const address = computed(() => addresses.defaultAddress ?? addresses.items[0] ?? null)
const methods = computed(() => paymentMethodsOf(checkout.options))
const methodIcon: Record<PaymentMethod, string> = { cash: 'o_payments', transfer: 'o_credit_card', click: 'o_account_balance_wallet', payme: 'o_account_balance_wallet' }
const onlyMethod = computed(() => {
  const only = methods.value.length === 1 ? methods.value[0] : undefined
  if (only === undefined || checkout.form.payment !== only) return null
  return checkout.prepaymentRequired && only === 'cash' ? null : only
})
const onlyMethodText = computed(() => (onlyMethod.value === null ? '' : t('checkout.methodLine', { title: t(`checkout.method.${onlyMethod.value}`), hint: t(`checkout.methodHint.${onlyMethod.value}`, { card: checkout.options?.transfer_card ?? '' }) })))
const subtotal = computed(() => checkout.newTotals?.subtotal ?? (delivery.quote?.deliverable ? delivery.quote.subtotal : cart.view.subtotal))
const fee = computed(() => checkout.newTotals?.delivery_fee ?? delivery.fee)
const total = computed(() => checkout.newTotals?.total ?? (delivery.quote?.deliverable ? delivery.quote.total : null))
const money = (amount: number) => formatMoney(amount, t('money.unit'))
const action = computed(() => (checkout.errorCode ? actionFor(checkout.errorCode) : 'none'))
const orderingEnabled = computed(() => orderingEnabledOf(checkout.options))
const underMinimum = computed(() => belowMinimum(subtotal.value, checkout.options))
const canPlace = computed(() => checkout.state === 'ready' && orderingEnabled.value && !underMinimum.value && !checkout.pending && address.value !== null && delivery.deliverable && total.value !== null && cart.view.count > 0 && !(checkout.prepaymentRequired && checkout.form.payment === 'cash'))
const placeLabel = computed(() => (total.value === null ? t('checkout.title') : t('checkout.place', { total: money(total.value) })))
const errorText = computed(() => {
  if (!checkout.errorCode) return ''
  if (checkout.clickUnavailable) return t('click.unavailableRefreshed')
  if (checkout.paymeUnavailable) return t('payme.unavailableRefreshed')
  if (checkout.errorCode === 'order.below_minimum' && checkout.minTotal !== null) return t('checkout.belowMinimum', { amount: money(checkout.minTotal) })
  if (checkout.errorCode === 'order.total_changed' && checkout.newTotals) return t('checkout.newTotals', { total: money(checkout.newTotals.total) })
  return translateErrorCode(t, checkout.errorCode)
})

async function submit(expected: number | null = null) {
  if (!canPlace.value && expected === null) return
  const order = await checkout.place(expected ?? total.value)
  if (!order) return
  orders.remember(order)
  await router.replace({ name: 'customer-order', params: { id: order.id } })
  if (order.payment_method === 'click') await clickPay.pay(order.id)
  if (order.payment_method === 'payme') await paymePay.pay(order.id)
}

watch(() => delivery.quote, (quote) => checkout.requirePrepayment(prepaymentRequired(quote)), { immediate: true })

function confirmNewTotal() {
  if (checkout.newTotals) void submit(checkout.newTotals.total)
}

function backToCart() {
  void router.push({ name: 'customer-cart' })
}

watch(address, (value) => {
  if (value) checkout.chooseAddress(value.id)
}, { immediate: true })

watch(
  [owner, () => addresses.state, () => address.value?.id ?? null, () => cart.server.subtotal],
  ([who, state, id]) => {
    if (who === null) delivery.reset()
    else if (state === 'ready') void delivery.refresh(id)
  },
  { immediate: true }
)

watch(() => cartSignature(cart.server.lines), (signature) => checkout.cartChanged(signature))

watch([placeLabel, canPlace], ([text, enabled]) => lease?.update({ text, enabled }))

onMounted(() => {
  void checkout.load()
  if (useMainButton) lease = telegram.showMainButton({ text: placeLabel.value, enabled: canPlace.value }, () => void submit())
})

onBeforeUnmount(() => {
  lease?.release()
  delivery.reset()
})
</script>

<template>
  <q-page class="checkout" :class="{ 'checkout--main-button': useMainButton }">
    <h1 class="checkout__title" data-test="checkout-title">{{ t('checkout.title') }}</h1>
    <p v-if="checkout.state === 'loading' || checkout.state === 'idle'" class="checkout__status" role="status" data-test="checkout-loading">
      <q-spinner size="20px" />
      <span>{{ t('checkout.loading') }}</span>
    </p>
    <div v-else-if="checkout.state === 'error'" class="checkout__status checkout__status--error" role="alert" data-test="checkout-load-error">
      <span>{{ t('checkout.loadError') }}</span>
      <AppButton variant="secondary" :label="t('checkout.retry')" data-test="checkout-retry" @click="checkout.load()" />
    </div>
    <template v-else>
      <section class="checkout__card" :aria-label="t('checkout.address')" data-test="checkout-address">
        <q-icon name="o_location_on" size="22px" class="checkout__pin" />
        <div v-if="address" class="checkout__address">
          <span class="checkout__label">{{ t('checkout.address') }}</span>
          <span data-test="checkout-address-line">{{ t('checkout.addressLine', { landmark: address.landmark, phone: address.phone }) }}</span>
        </div>
        <span v-else class="checkout__address" data-test="checkout-no-address">{{ t('checkout.noAddress') }}</span>
        <router-link v-if="address" class="checkout__link" :to="{ name: 'customer-addresses' }" data-test="checkout-change-address">{{ t('checkout.change') }}</router-link>
        <router-link v-else class="checkout__link" :to="{ name: 'customer-address-new' }" data-test="checkout-add-address">{{ t('checkout.addAddress') }}</router-link>
      </section>

      <fieldset class="checkout__group" data-test="checkout-substitution">
        <legend class="checkout__legend">{{ t('checkout.substitution') }}</legend>
        <div class="checkout__options" data-test="checkout-substitution-card">
          <label v-for="policy in substitutionPolicies" :key="policy" class="checkout__radio" :data-test="`policy-${policy}`">
            <input v-model="checkout.form.substitution" type="radio" name="substitution" :value="policy">
            <span class="checkout__radio-text">
              <span class="checkout__radio-title">{{ t(`checkout.policy.${policy}`) }}</span>
              <span class="checkout__radio-hint">{{ t(`checkout.policyHint.${policy}`) }}</span>
            </span>
          </label>
        </div>
      </fieldset>

      <fieldset class="checkout__group" data-test="checkout-payment">
        <legend class="checkout__legend">{{ t('checkout.payment') }}</legend>
        <p v-if="checkout.prepaymentRequired" class="checkout__prepay" role="note" data-test="checkout-prepayment">
          <q-icon name="o_info" size="20px" />
          <span>{{ t('yandex.prepaymentCheckout') }}</span>
        </p>
        <p v-if="onlyMethod" class="checkout__method" :data-test="`payment-${onlyMethod}`">
          <q-icon :name="methodIcon[onlyMethod]" size="22px" class="checkout__method-icon" />
          <span data-test="payment-only">{{ onlyMethodText }}</span>
        </p>
        <div v-else class="checkout__options" data-test="checkout-payment-card">
          <label v-for="method in methods" :key="method" class="checkout__radio" :data-test="`payment-${method}`">
            <input v-model="checkout.form.payment" type="radio" name="payment" :value="method" :disabled="checkout.prepaymentRequired && method === 'cash'" :data-test="`payment-input-${method}`">
            <span class="checkout__radio-text">
              <span class="checkout__radio-title">{{ t(`checkout.method.${method}`) }}</span>
              <span v-if="checkout.prepaymentRequired && method === 'cash'" class="checkout__radio-hint" data-test="payment-cash-disabled">{{ t('yandex.cashDisabled') }}</span>
              <span v-else class="checkout__radio-hint">{{ t(`checkout.methodHint.${method}`, { card: checkout.options?.transfer_card ?? '' }) }}</span>
            </span>
          </label>
        </div>
      </fieldset>

      <label class="checkout__note">
        <span class="checkout__legend">{{ t('checkout.note') }}</span>
        <textarea v-model="checkout.form.note" maxlength="500" rows="2" class="checkout__textarea" :placeholder="t('checkout.notePlaceholder')" data-test="checkout-note" />
      </label>

      <section class="checkout__totals" data-test="checkout-totals">
        <div class="checkout__line" data-test="checkout-subtotal"><span>{{ t('orders.subtotal') }}</span><MoneyText :amount="subtotal" size="md" /></div>
        <div class="checkout__line" data-test="checkout-fee"><span>{{ t('orders.fee') }}</span><MoneyText v-if="fee !== null" :amount="fee" size="md" /></div>
        <div class="checkout__line checkout__line--total" data-test="checkout-total"><span>{{ t('orders.total') }}</span><MoneyText v-if="total !== null" :amount="total" size="lg" /></div>
      </section>

      <p v-if="checkout.options && checkout.options.min_total > 0" class="checkout__status" :class="{ 'checkout__status--error': underMinimum }" data-test="checkout-min-total">
        <q-icon :name="underMinimum ? 'o_error_outline' : 'o_info'" size="20px" />
        <span>{{ t('checkout.minTotal', { amount: money(checkout.options.min_total) }) }}</span>
      </p>

      <div v-if="!orderingEnabled" class="checkout__status checkout__status--error" role="alert" data-test="checkout-paused">
        <q-icon name="o_pause_circle" size="20px" />
        <span>{{ t('checkout.paused') }}</span>
      </div>

      <div v-if="delivery.outside && !checkout.errorCode" class="checkout__status checkout__status--error" role="alert" data-test="checkout-outside">
        <span>{{ t('errors.order.outside_zones') }}</span>
        <router-link class="checkout__link" :to="{ name: 'customer-addresses' }">{{ t('checkout.changeAddress') }}</router-link>
      </div>

      <div v-if="checkout.errorCode" class="checkout__status checkout__status--error" role="alert" data-test="checkout-error">
        <q-icon name="o_error_outline" size="20px" />
        <span data-test="checkout-error-text">{{ errorText }}</span>
        <AppButton v-if="action === 'cart'" variant="secondary" :label="t('checkout.backToCart')" data-test="checkout-back-to-cart" @click="backToCart" />
        <router-link v-else-if="action === 'address'" class="checkout__link" :to="{ name: 'customer-addresses' }" data-test="checkout-error-address">{{ t('checkout.changeAddress') }}</router-link>
        <AppButton
          v-else-if="action === 'confirm_total' && checkout.newTotals"
          :label="t('checkout.confirmTotal', { total: money(checkout.newTotals.total) })"
          :loading="checkout.pending"
          data-test="checkout-confirm-total"
          @click="confirmNewTotal"
        />
      </div>

      <div v-if="!useMainButton" class="checkout__bar" data-test="checkout-bar">
        <AppButton size="lg" block :loading="checkout.pending" :disabled="!canPlace" :label="placeLabel" data-test="checkout-place" @click="submit()" />
      </div>
    </template>
  </q-page>
</template>

<style scoped>
.checkout { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4) var(--space-4) 0; }
.checkout--main-button { padding-bottom: var(--space-4); }
.checkout__title { margin: 0; font-size: var(--text-2xl); font-weight: 800; line-height: 32px; }
.checkout__status { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.checkout__status--error { color: var(--danger); }
.checkout__card { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-3); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.checkout__pin { color: var(--primary); }
.checkout__address { display: flex; flex-direction: column; flex: 1 1 auto; min-width: 0; gap: var(--space-1); font-size: var(--text-md); }
.checkout__label { font-size: var(--text-sm); color: var(--ink-2); }
.checkout__link { display: inline-flex; align-items: center; min-height: var(--touch); color: var(--primary); font-weight: 600; }
.checkout__group { display: flex; flex-direction: column; gap: var(--space-2); margin: 0; padding: 0; border: 0; }
.checkout__legend { margin-bottom: var(--space-1); font-size: var(--text-md); font-weight: 700; }
.checkout__options { display: flex; flex-direction: column; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); overflow: hidden; }
.checkout__radio { display: flex; align-items: center; gap: var(--space-3); min-height: var(--touch-lg); padding: var(--space-2) var(--space-3); cursor: pointer; }
.checkout__radio + .checkout__radio { border-top: 1px solid var(--line); }
.checkout__radio:has(input:checked) { background: var(--surface-2); }
.checkout__radio:has(input:focus-visible) { outline: 2px solid var(--primary); outline-offset: -2px; }
.checkout__radio input { flex: 0 0 auto; width: 20px; height: 20px; accent-color: var(--primary); }
.checkout__radio-text { display: flex; flex-direction: column; min-width: 0; }
.checkout__method { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); margin: 0; font-size: var(--text-md); }
.checkout__method-icon { flex: 0 0 auto; color: var(--primary); }
.checkout__radio-title { font-weight: 600; }
.checkout__radio-hint { font-size: var(--text-sm); color: var(--ink-2); }
.checkout__prepay { display: flex; align-items: flex-start; gap: var(--space-2); margin: 0; padding: var(--space-2) var(--space-3); border-radius: var(--radius-md); background: var(--surface-2); color: var(--ink); font-size: var(--text-sm); }
.checkout__note { display: flex; flex-direction: column; }
.checkout__textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); font: inherit; background: var(--surface); color: var(--ink); }
.checkout__totals { display: flex; flex-direction: column; gap: var(--space-2); }
.checkout__line { display: flex; align-items: center; justify-content: space-between; font-weight: 600; }
.checkout__line--total { font-weight: 700; }
.checkout__bar { position: sticky; bottom: 0; z-index: 1; margin: auto calc(-1 * var(--space-4)) 0; padding: var(--space-3) var(--space-4) calc(var(--space-3) + max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px))); background: var(--surface); border-top: 1px solid var(--line); box-shadow: var(--shadow-2); }
</style>
