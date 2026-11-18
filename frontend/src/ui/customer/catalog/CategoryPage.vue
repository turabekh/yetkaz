<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import ProductCard from '../../base/ProductCard.vue'
import CartControl from '../cart/CartControl.vue'
import CatalogStatus from './CatalogStatus.vue'
import Breadcrumbs from './Breadcrumbs.vue'
import { useCatalogStore } from '../../../core/stores/catalog'
import { localName } from '../../../core/domain/catalog'

const { t, locale } = useI18n()
const route = useRoute()
const catalog = useCatalogStore()
const sentinel = ref<HTMLElement | null>(null)
const id = computed(() => String(route.params.id))
const title = computed(() => (catalog.category ? localName(catalog.category.category, locale.value) : ''))
let observer: IntersectionObserver | null = null

watch(id, (next) => void catalog.loadCategory(next), { immediate: true })

onMounted(() => {
  if (typeof IntersectionObserver === 'undefined') return
  observer = new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting) && catalog.moreState !== 'error') void loadMoreAndRecheck()
  })
  watch(sentinel, (element, previous) => {
    if (previous) observer?.unobserve(previous)
    if (element) observer?.observe(element)
  }, { immediate: true })
})

async function loadMoreAndRecheck() {
  const loaded = await catalog.loadMore()
  await nextTick()
  const element = sentinel.value
  if (!loaded || !observer || !element) return
  observer.unobserve(element)
  observer.observe(element)
}

onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <q-page class="category">
    <CatalogStatus :state="catalog.categoryState" :error-code="catalog.categoryError" :empty="false" empty-text="" @retry="catalog.loadCategory(id)">
      <template v-if="catalog.category">
        <Breadcrumbs :crumbs="catalog.category.breadcrumbs" :current-id="catalog.category.category.id" />
        <h1 class="category__title" data-test="category-title">{{ title }}</h1>
        <nav v-if="catalog.category.children.length" class="category__chips" data-test="child-categories">
          <router-link v-for="child in catalog.category.children" :key="child.id" :to="`/c/${child.id}`" class="category__chip" data-test="child-category">
            {{ localName(child, locale) }}
          </router-link>
        </nav>
        <CatalogStatus state="ready" :empty="catalog.products.length === 0" :empty-text="t('catalog.noProducts')">
          <ul class="category__grid" data-test="product-grid">
            <li v-for="product in catalog.products" :key="product.id">
              <ProductCard :product="product" :to="`/p/${product.id}`"><template #action><CartControl :product="product" compact /></template></ProductCard>
            </li>
          </ul>
        </CatalogStatus>
        <div v-if="catalog.hasMore" ref="sentinel" class="category__more">
          <p v-if="catalog.moreState === 'error'" class="category__more-error" role="alert" data-test="more-error">{{ t('catalog.loadError') }}</p>
          <AppButton variant="secondary" block :label="t('catalog.loadMore')" :loading="catalog.moreState === 'loading'" data-test="load-more" @click="catalog.loadMore()" />
        </div>
      </template>
    </CatalogStatus>
  </q-page>
</template>

<style scoped>
.category { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); padding-bottom: var(--space-6); }
.category__title { margin: 0; font-size: var(--text-xl); font-weight: 800; line-height: 26px; }
.category__chips { display: flex; gap: var(--space-2); overflow-x: auto; padding-bottom: var(--space-1); }
.category__chip { display: inline-flex; align-items: center; flex: 0 0 auto; min-height: var(--touch); padding: 0 var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); font-weight: 600; text-decoration: none; }
.category__chip:focus-visible { outline: 2px solid var(--primary); }
.category__grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-3); margin: 0; padding: 0; list-style: none; }
.category__more { display: flex; flex-direction: column; gap: var(--space-2); padding-top: var(--space-2); }
.category__more-error { margin: 0; color: var(--danger); }
</style>
