<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import QtyStepper from '../../base/QtyStepper.vue'
import type { CartLine } from '../../../core/api/cart'
import type { ProductCardData } from '../../../core/api/catalog'
import { localName } from '../../../core/domain/catalog'
import { unitKey } from '../../../core/domain/cart'
import { useCartStore } from '../../../core/stores/cart'

const props = withDefaults(defineProps<{ product: ProductCardData | CartLine; size?: 'md' | 'lg'; compact?: boolean; addQty?: string }>(), { size: 'md', compact: false, addQty: '' })
const { t, locale } = useI18n()
const cart = useCartStore()
const productId = computed(() => ('product_id' in props.product ? props.product.product_id : props.product.id))
const line = computed(() => cart.line(productId.value))
const step = computed(() => Number(props.product.step))
const max = computed(() => (line.value?.max_qty ? Number(line.value.max_qty) : undefined))
const unitLabel = computed(() => t(unitKey(props.product.unit)))
const name = computed(() => localName(props.product, locale.value))
const canAdd = computed(() => props.product.availability !== 'out')

function change(qty: number) {
  void cart.setQty(props.product, qty)
}

function add() {
  void cart.setQty(props.product, props.addQty || props.product.step)
}
</script>

<template>
  <div v-if="cart.enabled" class="cart-control" :class="{ 'cart-control--compact': compact }" :aria-busy="cart.pending(productId)" data-test="cart-control">
    <QtyStepper
      v-if="line"
      :model-value="Number(line.qty)"
      :step="step"
      :min="step"
      :max="max"
      :unit-label="unitLabel"
      :group-label="t('cart.qtyOf', { name })"
      :compact="compact"
      data-test="cart-stepper"
      @update:model-value="change"
      @remove="change(0)"
    />
    <AppButton
      v-else-if="canAdd && compact"
      variant="secondary"
      icon-only
      icon="o_add"
      :label="t('cart.addNamed', { name })"
      data-test="add-to-cart"
      @click="add"
    />
    <AppButton
      v-else-if="canAdd"
      :size="size"
      :block="size === 'lg'"
      icon="o_add_shopping_cart"
      :label="t('cart.add')"
      :aria-label="t('cart.addNamed', { name })"
      data-test="add-to-cart"
      @click="add"
    />
  </div>
</template>

<style scoped>
.cart-control { display: flex; justify-content: flex-end; }
.cart-control--compact { width: 100%; min-height: 50px; }
.cart-control--compact :deep(.app-button) { width: 100%; min-height: 50px; }
</style>
