<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import ProductPhoto from './ProductPhoto.vue'
import StatusPill from './StatusPill.vue'
import ProductPrice from './ProductPrice.vue'
import type { ProductCardData } from '../../core/api/catalog'
import { availabilityView, localName } from '../../core/domain/catalog'

const props = withDefaults(defineProps<{ product: ProductCardData; to?: string | undefined }>(), { to: undefined })
const { t, locale } = useI18n()
const name = computed(() => localName(props.product, locale.value))
const pill = computed(() => availabilityView(props.product.availability))
</script>

<template>
  <article class="product-card" data-test="product-card">
    <component :is="to ? 'router-link' : 'div'" :to="to" class="product-card__link" data-test="product-card-link">
      <ProductPhoto :photo="product.photo" :alt="name" />
      <span class="product-card__name" data-test="product-card-name">{{ name }}</span>
    </component>
    <div class="product-card__foot">
      <div class="product-card__meta">
        <ProductPrice :price="product.price" :unit="product.unit" size="sm" />
        <StatusPill :class="{ 'product-card__pill--quiet': product.availability === 'in' }" :tone="pill.tone" :icon="pill.icon" :label="t(pill.labelKey)" />
      </div>
      <slot name="action" />
    </div>
  </article>
</template>

<style scoped>
.product-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-2);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
  min-width: 0;
  height: 100%;
  box-sizing: border-box;
}
.product-card__link { display: flex; flex-direction: column; gap: var(--space-2); color: inherit; text-decoration: none; }
.product-card__link:focus-visible { outline: 2px solid var(--primary); border-radius: var(--radius-md); }
.product-card__name {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: var(--text-sm);
  font-weight: 600;
  line-height: 17px;
  min-height: 34px;
}
.product-card__foot { display: flex; align-items: flex-end; justify-content: space-between; gap: var(--space-2); margin-top: auto; }
.product-card__meta { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; }
.product-card__pill--quiet { display: none; }
.product-card__foot { flex-wrap: wrap; }
.product-card__foot :deep(.cart-control--compact) { width: auto; flex: 0 0 auto; margin-left: auto; }
</style>
