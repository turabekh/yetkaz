<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import ProductPhoto from '../../base/ProductPhoto.vue'
import ProductPrice from '../../base/ProductPrice.vue'
import StatusPill from '../../base/StatusPill.vue'
import CatalogStatus from './CatalogStatus.vue'
import Breadcrumbs from './Breadcrumbs.vue'
import { useCatalogStore } from '../../../core/stores/catalog'
import { availabilityView, localName } from '../../../core/domain/catalog'

const { t, locale } = useI18n()
const route = useRoute()
const catalog = useCatalogStore()
const id = computed(() => String(route.params.id))
const slide = ref(0)
const reducedMotion = typeof window !== 'undefined' && typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
const product = computed(() => catalog.product)
const name = computed(() => (product.value ? localName(product.value, locale.value) : ''))
const pill = computed(() => (product.value ? availabilityView(product.value.availability) : null))
const photos = computed(() => {
  const current = product.value
  if (!current) return []
  if (current.photos.length) return current.photos
  return current.photo ? [current.photo] : []
})

function step(delta: number) {
  const total = photos.value.length
  if (total) slide.value = (slide.value + delta + total) % total
}

watch(id, (next) => {
  slide.value = 0
  void catalog.loadProduct(next)
}, { immediate: true })
</script>

<template>
  <q-page class="product">
    <CatalogStatus :state="catalog.productState" :error-code="catalog.productError" :empty="false" empty-text="" @retry="catalog.loadProduct(id)">
      <template v-if="product && pill">
        <Breadcrumbs :crumbs="product.breadcrumbs" />
        <q-carousel
          v-if="photos.length > 1"
          v-model="slide"
          swipeable
          :animated="!reducedMotion"
          :transition-duration="180"
          class="product__carousel"
          data-test="photo-carousel"
        >
          <q-carousel-slide v-for="(photo, index) in photos" :key="photo.full_url" :name="index" class="product__slide">
            <ProductPhoto :photo="photo" size="full" :alt="t('catalog.photoOf', { name, n: index + 1, total: photos.length })" />
          </q-carousel-slide>
        </q-carousel>
        <div v-if="photos.length > 1" class="product__nav" data-test="photo-nav">
          <button type="button" class="product__nav-button" :aria-label="t('catalog.prevPhoto')" data-test="photo-prev" @click="step(-1)">
            <q-icon name="o_chevron_left" size="24px" />
          </button>
          <span class="product__nav-count" data-test="photo-count">{{ t('catalog.photoCount', { n: slide + 1, total: photos.length }) }}</span>
          <button type="button" class="product__nav-button" :aria-label="t('catalog.nextPhoto')" data-test="photo-next" @click="step(1)">
            <q-icon name="o_chevron_right" size="24px" />
          </button>
        </div>
        <ProductPhoto v-else :photo="photos[0] ?? null" size="full" :alt="name" />
        <h1 class="product__name" data-test="product-name">{{ name }}</h1>
        <div class="product__meta">
          <ProductPrice :price="product.price" :unit="product.unit" size="xl" />
          <StatusPill :tone="pill.tone" :icon="pill.icon" :label="t(pill.labelKey)" data-test="product-availability" />
        </div>
        <div class="product__bar">
          <p class="product__hint" data-test="cart-soon">{{ t('catalog.cartSoon') }}</p>
          <AppButton size="lg" block disabled icon="o_add_shopping_cart" :label="t('catalog.addToCart')" data-test="add-to-cart" />
        </div>
      </template>
    </CatalogStatus>
  </q-page>
</template>

<style scoped>
.product { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); padding-bottom: calc(var(--touch-lg) + var(--space-6) * 2); }
.product__carousel { height: auto; aspect-ratio: 1 / 1; border-radius: var(--radius-md); background: var(--surface-2); }
.product__slide { padding: 0; }
.product__name { margin: 0; font-size: var(--text-2xl); font-weight: 800; line-height: 32px; }
.product__meta { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); flex-wrap: wrap; }
.product__bar { position: fixed; left: 0; right: 0; bottom: 0; display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-3) var(--space-4) calc(var(--space-3) + max(var(--tg-inset-bottom, 0px), env(safe-area-inset-bottom, 0px))); background: var(--surface); border-top: 1px solid var(--line); box-shadow: var(--shadow-2); }
.product__nav { display: flex; align-items: center; justify-content: center; gap: var(--space-3); }
.product__nav-button { display: inline-flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); padding: 0; border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); cursor: pointer; }
.product__nav-button:focus-visible { outline: 2px solid var(--primary); }
.product__nav-count { font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); }
.product__hint { margin: 0; font-size: var(--text-sm); color: var(--ink-2); text-align: center; }
</style>
