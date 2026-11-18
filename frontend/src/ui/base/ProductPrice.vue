<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { ProductUnit } from '../../core/api/products'
import { formatMoney } from '../../core/domain/money'
import { pricedPerUnit } from '../../core/domain/catalog'

const props = withDefaults(defineProps<{ price: number; unit: ProductUnit; size?: 'sm' | 'xl' }>(), { size: 'sm' })
const { t } = useI18n()
const text = computed(() => {
  const money = formatMoney(props.price, t('money.unit'))
  return pricedPerUnit(props.unit) ? t('catalog.pricePer', { price: money, unit: t(`catalog.units.${props.unit}`) }) : money
})
</script>

<template>
  <span class="product-price" :class="`product-price--${size}`" data-test="product-price">{{ text }}</span>
</template>

<style scoped>
.product-price { font-variant-numeric: tabular-nums; font-weight: 700; white-space: nowrap; }
.product-price--sm { font-size: var(--text-sm); }
.product-price--xl { font-size: var(--text-xl); font-weight: 800; }
</style>
