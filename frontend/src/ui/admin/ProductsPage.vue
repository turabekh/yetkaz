<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { productStatuses, type Product, type ProductStatus } from '../../core/api/products'
import { categoryOptions } from '../../core/domain/categoryTree'
import { pageCount } from '../../core/domain/productForm'
import { translateErrorCode } from '../../core/i18n/errors'
import { useCategoriesStore } from '../../core/stores/categories'
import { useProductsStore } from '../../core/stores/products'
import AdminPageHeader from './AdminPageHeader.vue'
import AppButton from '../base/AppButton.vue'
import DataTable, { type DataColumn } from '../base/DataTable.vue'
import EmptyState from '../base/EmptyState.vue'
import MoneyText from '../base/MoneyText.vue'
import StatusPill from '../base/StatusPill.vue'
import ProductPhoto from '../base/ProductPhoto.vue'

const searchDelayMs = 300
const allCategories = ''

const { t } = useI18n()
const router = useRouter()
const products = useProductsStore()
const categories = useCategoriesStore()

const searchText = ref(products.query.q)
const categoryId = ref<string>(products.query.categoryId ?? allCategories)
const status = ref<ProductStatus>(products.query.status)
let searchTimer: ReturnType<typeof setTimeout> | null = null

const options = computed(() => categoryOptions(categories.items))
const categoryNames = computed(() => new Map(categories.items.map((item) => [item.id, item.name_uz])))
const page = computed(() => Math.floor(products.query.offset / products.query.limit) + 1)
const pages = computed(() => pageCount(products.total, products.query.limit))
const listError = computed(() => (products.errorCode ? translateErrorCode(t, products.errorCode) : ''))

const columns = computed<DataColumn[]>(() => [
  { key: 'photo', label: t('productsAdmin.colPhoto') },
  { key: 'name', label: t('productsAdmin.colName') },
  { key: 'category', label: t('productsAdmin.colCategory') },
  { key: 'unit', label: t('productsAdmin.colUnit') },
  { key: 'price', label: t('productsAdmin.colPrice'), numeric: true },
  { key: 'shelf', label: t('productsAdmin.colShelf') },
  { key: 'status', label: t('productsAdmin.colStatus') }
])

function categoryName(product: Product): string {
  if (!product.category_id) return t('productsAdmin.noCategory')
  return categoryNames.value.get(product.category_id) ?? t('productsAdmin.noCategory')
}

function onSearch() {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    searchTimer = null
    void products.search(searchText.value)
  }, searchDelayMs)
}

function onCategory() {
  void products.filterCategory(categoryId.value === allCategories ? null : categoryId.value)
}

function onStatus() {
  void products.filterStatus(status.value)
}

function openProduct(product: Product) {
  void router.push({ name: 'admin-product-edit', params: { id: product.id } })
}

onMounted(() => {
  void products.load()
  if (categories.state !== 'ready') void categories.load()
})

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer)
})
</script>

<template>
  <q-page class="products-page">
    <AdminPageHeader :title="t('productsAdmin.title')">
      <template #action>
        <button type="button" class="products-page__icon" :aria-label="t('productsAdmin.import')" data-test="product-import" @click="router.push({ name: 'admin-product-import' })">
          <q-icon name="o_upload_file" size="24px" />
        </button>
        <AppButton icon="o_add" :label="t('productsAdmin.add')" data-test="product-add" @click="router.push({ name: 'admin-product-new' })" />
      </template>
    </AdminPageHeader>

    <div class="products-page__filters">
      <label class="product-filter product-filter--search">
        <q-icon class="product-filter__icon" name="o_search" size="20px" />
        <input v-model="searchText" type="search" :aria-label="t('productsAdmin.search')" :placeholder="t('productsAdmin.search')" data-test="product-search" @input="onSearch">
      </label>
      <label class="product-filter">
        <span>{{ t('productsAdmin.category') }}</span>
        <select v-model="categoryId" data-test="product-category-filter" @change="onCategory">
          <option :value="allCategories">{{ t('productsAdmin.allCategories') }}</option>
          <option v-for="option in options" :key="option.id" :value="option.id">{{ option.label }}</option>
        </select>
      </label>
      <label class="product-filter">
        <span>{{ t('productsAdmin.status') }}</span>
        <select v-model="status" data-test="product-status-filter" @change="onStatus">
          <option v-for="option in productStatuses" :key="option" :value="option">{{ t(`productsAdmin.statuses.${option}`) }}</option>
        </select>
      </label>
    </div>

    <div v-if="products.state === 'loading' || products.state === 'idle'" class="products-page__status" data-test="product-loading">
      <q-spinner size="24px" />
      <span>{{ t('base.loading') }}</span>
    </div>
    <div v-else-if="products.state === 'error'" class="products-page__error" role="alert" data-test="product-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ listError }}</span>
      <AppButton variant="secondary" :label="t('productsAdmin.retry')" @click="products.load()" />
    </div>
    <EmptyState v-else-if="products.items.length === 0" :text="t('productsAdmin.empty')" icon="o_inventory_2" data-test="product-empty" />
    <template v-else>
      <ul class="products-page__rows" data-test="product-rows">
        <li v-for="row in products.items" :key="row.id">
          <router-link :to="{ name: 'admin-product-edit', params: { id: row.id } }" class="product-row" data-test="product-row">
            <span class="product-row__photo"><ProductPhoto :photo="row.photo" :alt="row.name_uz" /></span>
            <span class="product-row__text">
              <span class="product-row__name" data-test="product-row-name">{{ row.name_uz }}</span>
              <span class="product-row__meta">
                <span data-test="product-row-category">{{ categoryName(row) }}</span>
                <MoneyText :amount="row.price" size="sm" data-test="product-row-price" />
                <span class="product-row__status" :class="{ 'product-row__status--off': !row.active }" data-test="product-row-status">
                  <q-icon :name="row.active ? 'o_check_circle' : 'o_block'" size="16px" />
                  <span>{{ t(row.active ? 'productsAdmin.statuses.active' : 'productsAdmin.statuses.inactive') }}</span>
                </span>
              </span>
            </span>
          </router-link>
        </li>
      </ul>
      <DataTable class="products-page__table" :columns="columns" :rows="products.items" @row-click="openProduct">
        <template #cell-photo="{ row }">
          <div class="product-thumb" data-test="product-thumb"><ProductPhoto :photo="row.photo" :alt="row.name_uz" /></div>
        </template>
        <template #cell-name="{ row }">
          <router-link :to="{ name: 'admin-product-edit', params: { id: row.id } }" class="product-link" data-test="product-link" @click.stop>
            {{ row.name_uz }}
          </router-link>
        </template>
        <template #cell-category="{ row }">{{ categoryName(row) }}</template>
        <template #cell-unit="{ row }">{{ t(`productsAdmin.units.${row.unit}`) }}</template>
        <template #cell-price="{ row }"><MoneyText :amount="row.price" size="sm" /></template>
        <template #cell-shelf="{ row }">{{ row.shelf_location ?? '' }}</template>
        <template #cell-status="{ row }">
          <StatusPill
            :tone="row.active ? 'done' : 'neutral'"
            :icon="row.active ? 'o_check_circle' : 'o_block'"
            :label="t(row.active ? 'productsAdmin.statuses.active' : 'productsAdmin.statuses.inactive')"
          />
        </template>
      </DataTable>
      <nav class="products-page__pager" :aria-label="t('productsAdmin.title')">
        <button type="button" class="products-page__icon" :aria-label="t('productsAdmin.prev')" :disabled="page <= 1" data-test="product-prev" @click="products.goToPage(page - 2)">
          <q-icon name="o_chevron_left" size="24px" />
        </button>
        <span class="products-page__page" data-test="product-page">{{ t('productsAdmin.pageShort', { page, pages }) }}</span>
        <button type="button" class="products-page__icon" :aria-label="t('productsAdmin.next')" :disabled="page >= pages" data-test="product-next" @click="products.goToPage(page)">
          <q-icon name="o_chevron_right" size="24px" />
        </button>
      </nav>
      <p class="products-page__total" data-test="product-total">{{ t('productsAdmin.total', { count: products.total }) }}</p>
    </template>
  </q-page>
</template>

<style scoped>
.products-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.products-page__filters { display: flex; flex-wrap: wrap; gap: var(--space-3); }
.products-page__status, .products-page__error { display: flex; align-items: center; gap: var(--space-2); }
.products-page__status { color: var(--ink-2); }
.products-page__error { color: var(--danger); flex-wrap: wrap; margin: 0; }
.products-page__pager { display: flex; align-items: center; justify-content: center; gap: var(--space-3); font-size: var(--text-sm); }
.products-page__page { font-variant-numeric: tabular-nums; font-weight: 700; }
.products-page__total { margin: 0; text-align: center; color: var(--ink-2); font-size: var(--text-xs); }
.products-page__icon { flex: none; width: var(--touch); height: var(--touch); display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); cursor: pointer; }
.products-page__icon:disabled { cursor: default; color: var(--line-strong); }
.products-page__rows { display: none; list-style: none; margin: 0; padding: 0; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); }
.products-page__rows li + li { border-top: 1px solid var(--line); }
.product-row { display: flex; align-items: center; gap: var(--space-3); min-height: var(--touch-lg); padding: var(--space-2) var(--space-3); color: var(--ink); text-decoration: none; }
.product-row__photo { flex: none; width: 44px; }
.product-row__text { min-width: 0; display: flex; flex-direction: column; gap: var(--space-1); }
.product-row__name { font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-row__meta { display: flex; flex-wrap: wrap; align-items: center; column-gap: var(--space-3); color: var(--ink-2); font-size: var(--text-xs); }
.product-row__status { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--primary); }
.product-row__status--off { color: var(--ink-2); }
.product-filter--search { position: relative; }
.product-filter__icon { position: absolute; left: var(--space-3); top: 50%; transform: translateY(-50%); color: var(--ink-2); pointer-events: none; }
.product-filter--search input { padding-left: var(--space-10); }
.product-filter { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); flex: 1 1 160px; }
.product-filter--search { flex: 2 1 240px; }
.product-filter input, .product-filter select {
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
}
.product-thumb { width: 40px; }
.product-link { color: var(--primary); font-weight: 600; text-decoration: none; }
@media (max-width: 599px) {
  .products-page { padding: var(--space-3) var(--space-4) var(--space-4); gap: var(--space-3); }
  .products-page__filters { gap: var(--space-2); }
  .product-filter { flex: 1 1 130px; min-width: 0; }
  .product-filter--search { flex: 1 1 100%; }
  .product-filter input, .product-filter select { min-height: 44px; min-width: 0; }
  .products-page__rows { display: block; }
  .products-page__table { display: none; }
}
</style>
