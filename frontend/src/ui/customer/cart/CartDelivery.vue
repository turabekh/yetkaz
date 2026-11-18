<script setup lang="ts">
import { computed, onBeforeUnmount, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import { formatMoney } from '../../../core/domain/money'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useCartStore } from '../../../core/stores/cart'
import { useCartDeliveryStore } from '../../../core/stores/cartDelivery'
import { useAddressOwner } from '../address/useAddressOwner'

const { t } = useI18n()
const delivery = useCartDeliveryStore()
const cart = useCartStore()
const { addresses, owner } = useAddressOwner()
const addressId = computed(() => (addresses.defaultAddress ?? addresses.items[0] ?? null)?.id ?? null)
const total = computed(() => (delivery.quote?.deliverable ? delivery.quote.total : null))
const hint = computed(() => (delivery.toFree === null ? '' : t('delivery.toFree', { amount: formatMoney(delivery.toFree, t('money.unit')) })))

watch(
  [owner, () => addresses.state, addressId, () => cart.server.subtotal],
  ([who, state, id]) => {
    if (who === null) delivery.reset()
    else if (state === 'ready') void delivery.refresh(id)
  },
  { immediate: true }
)

onBeforeUnmount(() => delivery.reset())
</script>

<template>
  <section v-if="owner !== null" class="cart-delivery" :aria-label="t('delivery.title')" data-test="cart-delivery">
    <p v-if="addresses.state === 'error' || delivery.state === 'error'" class="cart-delivery__row cart-delivery__row--error" role="alert" data-test="delivery-error">
      <q-icon name="o_error_outline" size="20px" />
      <span>{{ delivery.errorCode ? translateErrorCode(t, delivery.errorCode) : t('delivery.loadError') }}</span>
    </p>
    <p v-else-if="delivery.state === 'no_address'" class="cart-delivery__row" data-test="delivery-no-address">
      <q-icon name="o_location_off" size="20px" />
      <span>{{ t('delivery.noAddress') }}</span>
      <router-link class="cart-delivery__link" :to="{ name: 'customer-address-new' }" data-test="delivery-add-address">{{ t('delivery.addAddress') }}</router-link>
    </p>
    <p v-else-if="delivery.outside" class="cart-delivery__row cart-delivery__row--error" role="alert" data-test="delivery-outside">
      <q-icon name="o_wrong_location" size="20px" />
      <span>{{ t('errors.delivery.outside_zones') }}</span>
      <router-link class="cart-delivery__link" :to="{ name: 'customer-addresses' }" data-test="delivery-change-address">{{ t('delivery.changeAddress') }}</router-link>
    </p>
    <template v-else-if="delivery.deliverable">
      <div class="cart-delivery__line" data-test="delivery-fee">
        <span>{{ t('delivery.fee') }}</span>
        <StatusPill v-if="delivery.fee === 0" tone="done" icon="o_local_shipping" :label="t('delivery.free')" data-test="delivery-free" />
        <MoneyText v-else :amount="delivery.fee ?? 0" size="md" />
      </div>
      <p v-if="hint" class="cart-delivery__hint" data-test="delivery-to-free">{{ hint }}</p>
      <div class="cart-delivery__line cart-delivery__total" data-test="cart-total">
        <span>{{ t('delivery.total') }}</span>
        <MoneyText v-if="total !== null" :amount="total" size="lg" />
      </div>
    </template>
    <p v-else class="cart-delivery__row" role="status" data-test="delivery-loading">
      <q-spinner size="20px" />
      <span>{{ t('delivery.loading') }}</span>
    </p>
  </section>
</template>

<style scoped>
.cart-delivery { display: flex; flex-direction: column; gap: var(--space-2); }
.cart-delivery__row { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); margin: 0; color: var(--ink-2); }
.cart-delivery__row--error { color: var(--danger); }
.cart-delivery__link { display: inline-flex; align-items: center; min-height: var(--touch); color: var(--primary); font-weight: 600; }
.cart-delivery__line { display: flex; align-items: center; justify-content: space-between; font-weight: 600; }
.cart-delivery__total { font-weight: 700; }
.cart-delivery__hint { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
</style>
