<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { productUnits } from '../../core/api/products'
import { categoryOptions } from '../../core/domain/categoryTree'
import {
  addAlias,
  addBarcode,
  canBeWeighed,
  cleanBarcode,
  emptyProductForm,
  formatPriceInput,
  formFromProduct,
  prefilledProductForm,
  productErrorField,
  removeAlias,
  removeBarcode,
  type ProductField,
  type ProductForm
} from '../../core/domain/productForm'
import { translateErrorCode, translateFieldErrors } from '../../core/i18n/errors'
import { useCategoriesStore } from '../../core/stores/categories'
import { useProductsStore } from '../../core/stores/products'
import AdminPageHeader from './AdminPageHeader.vue'
import AppButton from '../base/AppButton.vue'
import BarcodeScanner from '../base/BarcodeScanner.vue'
import ProductPhoto from '../base/ProductPhoto.vue'
import { maxProductPhotos } from '../../core/domain/productPhotos'

const noCategory = ''

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const products = useProductsStore()
const categories = useCategoriesStore()

const productId = computed(() => (typeof route.params.id === 'string' ? route.params.id : null))
const initial = ref<ProductForm>(emptyProductForm())
const form = ref<ProductForm>(emptyProductForm())
const aliasDraft = ref('')
const barcodeDraft = ref('')
const barcodeScanOpen = ref(false)
const barcodeDraftInvalid = ref(false)
const categoryChoice = ref<string>(noCategory)
const cameraInput = ref<HTMLInputElement | null>(null)
const chooserInput = ref<HTMLInputElement | null>(null)

const photos = computed(() => products.current?.photos ?? [])
const photosFull = computed(() => photos.value.length >= maxProductPhotos)
const photoError = computed(() => (products.photoErrorCode ? translateErrorCode(t, products.photoErrorCode) : ''))

const options = computed(() => categoryOptions(categories.items))
const weighedAllowed = computed(() => canBeWeighed(form.value.unit))
const learnedAliases = computed(() => (products.current?.aliases ?? []).filter((alias) => alias.source === 'learned'))
const title = computed(() =>
  products.current ? t('productsAdmin.editTitle', { name: products.current.name_uz }) : t('productsAdmin.newTitle')
)
const editorError = computed(() => (products.editorErrorCode ? translateErrorCode(t, products.editorErrorCode) : ''))

const fieldErrors = computed<Partial<Record<ProductField, string>>>(() => {
  const error = products.actionError
  if (!error) return {}
  const translated = translateFieldErrors(t, error.fields) as Partial<Record<ProductField, string>>
  const field = productErrorField(error.code)
  if (field) translated[field] = translateErrorCode(t, error.code)
  if (error.code === 'product.name_invalid') translated.name_ru = translateErrorCode(t, error.code)
  return translated
})

const generalError = computed(() => {
  const error = products.actionError
  if (!error || productErrorField(error.code) || error.fields) return ''
  return translateErrorCode(t, error.code)
})

function reset() {
  const next = products.current ? formFromProduct(products.current) : prefilledProductForm(route.query.barcode)
  initial.value = next
  form.value = { ...next, aliases: [...next.aliases], barcodes: [...next.barcodes] }
  categoryChoice.value = next.category_id ?? noCategory
}

watch(
  () => form.value.unit,
  (unit) => {
    if (!canBeWeighed(unit)) form.value.is_weighed = false
  }
)

watch(categoryChoice, (value) => {
  form.value.category_id = value === noCategory ? null : value
})

function onPrice(event: Event) {
  const input = event.target as HTMLInputElement
  form.value.priceText = formatPriceInput(input.value)
  input.value = form.value.priceText
}

function onAddAlias() {
  form.value.aliases = addAlias(form.value.aliases, aliasDraft.value)
  aliasDraft.value = ''
}

function onRemoveAlias(text: string) {
  form.value.aliases = removeAlias(form.value.aliases, text)
}

function onAddBarcode(code = barcodeDraft.value) {
  if (cleanBarcode(code) === null) {
    barcodeDraft.value = code
    barcodeDraftInvalid.value = true
    return
  }
  form.value.barcodes = addBarcode(form.value.barcodes, code)
  barcodeDraft.value = ''
  barcodeDraftInvalid.value = false
}

function onScannedBarcode(code: string) {
  onAddBarcode(code)
  barcodeScanOpen.value = false
}

function onRemoveBarcode(code: string) {
  form.value.barcodes = removeBarcode(form.value.barcodes, code)
}

async function onPhotoFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) await products.uploadPhoto(file)
}

async function submit() {
  const wasNew = !products.current
  const result = await products.save(initial.value, form.value)
  if (!result) return
  reset()
  if (wasNew) await router.replace({ name: 'admin-product-edit', params: { id: result.id } })
}

async function load() {
  await products.open(productId.value)
  reset()
}

watch(productId, (next, previous) => {
  if (next !== previous && !(next && products.current?.id === next)) void load()
})

onMounted(() => {
  void load()
  if (categories.state !== 'ready') void categories.load()
})
</script>

<template>
  <q-page class="product-form-page">
    <AdminPageHeader :title="title">
      <template #action>
        <AppButton variant="quiet" icon="o_arrow_back" :label="t('productsAdmin.back')" data-test="product-back" @click="router.push({ name: 'admin-products' })" />
        <AppButton v-if="productId" variant="secondary" icon="o_history" :label="t('stockOverview.history')" data-test="product-stock-history" @click="router.push({ name: 'admin-stock-history', params: { productId } })" />
        <AppButton v-if="productId" variant="secondary" icon="o_remove_shopping_cart" :label="t('productsAdmin.writeOffAdjust')" data-test="product-stock-adjust" @click="router.push({ name: 'admin-stock-adjust', query: { product: productId } })" />
      </template>
    </AdminPageHeader>

    <div v-if="products.editorState === 'loading' || products.editorState === 'idle'" class="product-form-page__status" data-test="product-form-loading">
      <q-spinner size="24px" />
      <span>{{ t('base.loading') }}</span>
    </div>
    <div v-else-if="products.editorState === 'error'" class="product-form-page__error" role="alert" data-test="product-form-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ editorError }}</span>
      <AppButton variant="secondary" :label="t('productsAdmin.retry')" @click="load()" />
    </div>
    <form v-else class="product-form" data-test="product-form" novalidate @submit.prevent="submit">
      <label class="product-field">
        <span>{{ t('productsAdmin.nameUz') }}</span>
        <input v-model="form.name_uz" required maxlength="200" :aria-invalid="fieldErrors.name_uz ? true : undefined" data-test="product-name-uz">
        <small v-if="fieldErrors.name_uz" class="product-field__error" data-test="product-name-uz-error">{{ fieldErrors.name_uz }}</small>
      </label>
      <label class="product-field">
        <span>{{ t('productsAdmin.nameRu') }}</span>
        <input v-model="form.name_ru" required maxlength="200" :aria-invalid="fieldErrors.name_ru ? true : undefined" data-test="product-name-ru">
        <small v-if="fieldErrors.name_ru" class="product-field__error" data-test="product-name-ru-error">{{ fieldErrors.name_ru }}</small>
      </label>
      <label class="product-field">
        <span>{{ t('productsAdmin.category') }}</span>
        <select v-model="categoryChoice" data-test="product-category">
          <option :value="noCategory">{{ t('productsAdmin.noCategory') }}</option>
          <option v-for="option in options" :key="option.id" :value="option.id">{{ option.label }}</option>
        </select>
        <small v-if="fieldErrors.category_id" class="product-field__error" data-test="product-category-error">{{ fieldErrors.category_id }}</small>
      </label>
      <div class="product-form__row">
        <label class="product-field">
          <span>{{ t('productsAdmin.unit') }}</span>
          <select v-model="form.unit" data-test="product-unit">
            <option v-for="unit in productUnits" :key="unit" :value="unit">{{ t(`productsAdmin.units.${unit}`) }}</option>
          </select>
          <small v-if="fieldErrors.unit" class="product-field__error" data-test="product-unit-error">{{ fieldErrors.unit }}</small>
        </label>
        <label class="product-field">
          <span>{{ t('productsAdmin.step') }}</span>
          <input v-model="form.step" inputmode="decimal" :aria-invalid="fieldErrors.step ? true : undefined" data-test="product-step">
          <small v-if="fieldErrors.step" class="product-field__error" data-test="product-step-error">{{ fieldErrors.step }}</small>
        </label>
      </div>
      <label v-if="weighedAllowed" class="product-check">
        <input v-model="form.is_weighed" type="checkbox" data-test="product-weighed">
        <span>{{ t('productsAdmin.weighed') }}</span>
      </label>
      <small v-else class="product-field__hint" data-test="product-weighed-hint">{{ t('productsAdmin.weighedHint') }}</small>
      <small v-if="fieldErrors.is_weighed" class="product-field__error" data-test="product-weighed-error">{{ fieldErrors.is_weighed }}</small>
      <label class="product-field">
        <span>{{ t('productsAdmin.price') }}</span>
        <input
          :value="form.priceText"
          inputmode="numeric"
          required
          :aria-invalid="fieldErrors.price ? true : undefined"
          data-test="product-price"
          @input="onPrice"
        >
        <small v-if="fieldErrors.price" class="product-field__error" data-test="product-price-error">{{ fieldErrors.price }}</small>
      </label>
      <div class="product-form__row">
        <label class="product-field">
          <span>{{ t('productsAdmin.shelf') }}</span>
          <input v-model="form.shelf_location" maxlength="64" data-test="product-shelf">
          <small v-if="fieldErrors.shelf_location" class="product-field__error" data-test="product-shelf-error">{{ fieldErrors.shelf_location }}</small>
        </label>
        <label class="product-field">
          <span>{{ t('productsAdmin.threshold') }}</span>
          <input v-model="form.low_stock_threshold" inputmode="decimal" data-test="product-threshold">
          <small v-if="fieldErrors.low_stock_threshold" class="product-field__error" data-test="product-threshold-error">{{ fieldErrors.low_stock_threshold }}</small>
        </label>
      </div>
      <label class="product-check">
        <input v-model="form.track_expiry" type="checkbox" data-test="product-track-expiry">
        <span>{{ t('productsAdmin.trackExpiry') }}</span>
      </label>
      <label class="product-check">
        <input v-model="form.active" type="checkbox" data-test="product-active">
        <span>{{ t('productsAdmin.active') }}</span>
      </label>

      <fieldset class="product-aliases">
        <legend>{{ t('productsAdmin.aliases') }}</legend>
        <ul v-if="form.aliases.length > 0" class="product-chips" data-test="product-aliases">
          <li v-for="alias in form.aliases" :key="alias" class="product-chip" data-test="product-alias">
            <span>{{ alias }}</span>
            <button type="button" class="product-chip__remove" :aria-label="t('productsAdmin.aliasRemove', { name: alias })" data-test="product-alias-remove" @click="onRemoveAlias(alias)">
              <q-icon name="o_close" size="18px" />
            </button>
          </li>
        </ul>
        <p v-else class="product-field__hint" data-test="product-aliases-empty">{{ t('productsAdmin.noAliases') }}</p>
        <div class="product-aliases__add">
          <input v-model="aliasDraft" maxlength="200" :placeholder="t('productsAdmin.aliasPlaceholder')" :aria-label="t('productsAdmin.aliasPlaceholder')" data-test="product-alias-input" @keydown.enter.prevent="onAddAlias">
          <AppButton variant="secondary" icon="o_add" :label="t('productsAdmin.aliasAdd')" data-test="product-alias-add" @click="onAddAlias" />
        </div>
        <small v-if="fieldErrors.aliases" class="product-field__error" data-test="product-aliases-error">{{ fieldErrors.aliases }}</small>
        <template v-if="learnedAliases.length > 0">
          <span class="product-field__hint">{{ t('productsAdmin.learned') }}</span>
          <ul class="product-chips" data-test="product-learned-aliases">
            <li v-for="alias in learnedAliases" :key="alias.id" class="product-chip product-chip--learned" data-test="product-learned-alias">
              {{ t('productsAdmin.learnedHits', { text: alias.text, hits: alias.hits }) }}
            </li>
          </ul>
        </template>
      </fieldset>

      <fieldset class="product-aliases" data-test="product-barcodes-section">
        <legend>{{ t('productsAdmin.barcodes') }}</legend>
        <ul v-if="form.barcodes.length > 0" class="product-chips" data-test="product-barcodes">
          <li v-for="code in form.barcodes" :key="code" class="product-chip" data-test="product-barcode">
            <span>{{ code }}</span>
            <button type="button" class="product-chip__remove" :aria-label="t('productsAdmin.barcodeRemove', { code })" data-test="product-barcode-remove" @click="onRemoveBarcode(code)">
              <q-icon name="o_close" size="18px" />
            </button>
          </li>
        </ul>
        <p v-else class="product-field__hint" data-test="product-barcodes-empty">{{ t('productsAdmin.noBarcodes') }}</p>
        <div class="product-aliases__add">
          <input v-model="barcodeDraft" maxlength="64" autocomplete="off" :placeholder="t('productsAdmin.barcodePlaceholder')" :aria-label="t('productsAdmin.barcodePlaceholder')" :aria-invalid="barcodeDraftInvalid ? true : undefined" data-test="product-barcode-input" @input="barcodeDraftInvalid = false" @keydown.enter.prevent="onAddBarcode()">
          <AppButton variant="secondary" icon="o_add" :label="t('productsAdmin.barcodeAdd')" data-test="product-barcode-add" @click="onAddBarcode()" />
        </div>
        <small v-if="barcodeDraftInvalid" class="product-field__error" role="alert" data-test="product-barcode-input-error">{{ t('errors.product.barcode_invalid') }}</small>
        <AppButton
          variant="quiet"
          icon="o_qr_code_scanner"
          :label="barcodeScanOpen ? t('productsAdmin.barcodeScanHide') : t('productsAdmin.barcodeScan')"
          data-test="product-barcode-scan"
          @click="barcodeScanOpen = !barcodeScanOpen"
        />
        <BarcodeScanner v-if="barcodeScanOpen" @scanned="onScannedBarcode" />
        <small v-if="fieldErrors.barcodes" class="product-field__error" data-test="product-barcodes-error">{{ fieldErrors.barcodes }}</small>
      </fieldset>

      <fieldset class="product-aliases" data-test="product-photos-section">
        <legend>{{ t('productsAdmin.photos') }}</legend>
        <p v-if="!products.current" class="product-field__hint" data-test="product-photos-save-first">{{ t('productsAdmin.photosSaveFirst') }}</p>
        <template v-else>
          <ul v-if="photos.length > 0" class="product-photos" data-test="product-photos">
            <li v-for="(photo, index) in photos" :key="photo.id" class="product-photos__item" data-test="product-photo-item">
              <ProductPhoto :photo="photo" :alt="t('productsAdmin.photoAlt', { n: index + 1, name: products.current.name_uz })" />
              <span v-if="index === 0" class="product-photos__primary" data-test="product-photo-primary">
                <q-icon name="o_star" size="16px" />
                <span>{{ t('productsAdmin.photoPrimary') }}</span>
              </span>
              <div class="product-photos__actions">
                <button
                  v-if="index > 0"
                  type="button"
                  class="product-chip__remove"
                  :disabled="products.photoPending"
                  :aria-label="t('productsAdmin.photoMakeFirst', { n: index + 1 })"
                  data-test="product-photo-first"
                  @click="products.makePhotoFirst(photo.id)"
                >
                  <q-icon name="o_star_border" size="20px" />
                </button>
                <button
                  type="button"
                  class="product-chip__remove"
                  :disabled="products.photoPending"
                  :aria-label="t('productsAdmin.photoRemove', { n: index + 1 })"
                  data-test="product-photo-remove"
                  @click="products.removePhoto(photo.id)"
                >
                  <q-icon name="o_delete" size="20px" />
                </button>
              </div>
            </li>
          </ul>
          <p v-else class="product-field__hint" data-test="product-photos-empty">{{ t('productsAdmin.noPhotos') }}</p>
          <input ref="cameraInput" type="file" accept="image/*" capture="environment" class="product-photos__file" tabindex="-1" aria-hidden="true" data-test="product-photo-camera-input" @change="onPhotoFile">
          <input ref="chooserInput" type="file" accept="image/*" class="product-photos__file" tabindex="-1" aria-hidden="true" data-test="product-photo-choose-input" @change="onPhotoFile">
          <div class="product-aliases__add">
            <AppButton icon="o_photo_camera" :label="t('productsAdmin.photoTake')" :loading="products.photoPending" :disabled="photosFull" data-test="product-photo-take" @click="cameraInput?.click()" />
            <AppButton variant="secondary" icon="o_image" :label="t('productsAdmin.photoChoose')" :disabled="products.photoPending || photosFull" data-test="product-photo-choose" @click="chooserInput?.click()" />
          </div>
          <p v-if="photosFull" class="product-field__hint" data-test="product-photos-full">{{ translateErrorCode(t, 'product.photo_limit') }}</p>
          <p class="product-form-page__live" role="status" aria-live="polite" data-test="product-photo-status">{{ products.photoPending ? t('productsAdmin.photoUploading') : '' }}</p>
          <p v-if="photoError" class="product-form-page__error" role="alert" data-test="product-photo-error">
            <q-icon name="o_error" size="20px" />
            <span>{{ photoError }}</span>
          </p>
        </template>
      </fieldset>

      <p v-if="generalError" class="product-form-page__error" role="alert" data-test="product-save-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ generalError }}</span>
      </p>
      <p class="product-form-page__live" role="status" aria-live="polite" data-test="product-saved">{{ products.saved ? t('productsAdmin.saved') : '' }}</p>

      <div class="product-form__actions">
        <AppButton
          type="submit"
          size="lg"
          :label="products.current ? t('productsAdmin.save') : t('productsAdmin.create')"
          :loading="products.pending"
          data-test="product-submit"
        />
      </div>
    </form>
  </q-page>
</template>

<style scoped>
.product-form-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.product-form-page__status, .product-form-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.product-form-page__status { color: var(--ink-2); }
.product-form-page__error { color: var(--danger); flex-wrap: wrap; }
.product-form-page__live { margin: 0; color: var(--primary); font-size: var(--text-sm); min-height: 1em; }
.product-form { display: flex; flex-direction: column; gap: var(--space-3); max-width: 560px; }
.product-form__row { display: flex; flex-wrap: wrap; gap: var(--space-3); }
.product-form__row > .product-field { flex: 1 1 160px; }
.product-form__actions { display: flex; justify-content: flex-end; position: sticky; bottom: 0; padding: var(--space-2) 0; background: var(--ground); }
.product-field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.product-field input, .product-field select, .product-aliases__add input {
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
}
.product-field__error { color: var(--danger); font-size: var(--text-sm); }
.product-field__hint { color: var(--ink-2); font-size: var(--text-sm); margin: 0; }
.product-check { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); }
.product-check input { width: 20px; height: 20px; }
.product-aliases { display: flex; flex-direction: column; gap: var(--space-2); border: 1px solid var(--line); border-radius: var(--radius-md); padding: var(--space-3); margin: 0; }
.product-aliases__add { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.product-aliases__add input { flex: 1 1 160px; }
.product-chips { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: var(--space-2); }
.product-chip { display: inline-flex; align-items: center; gap: var(--space-1); min-height: 36px; padding: 0 var(--space-1) 0 var(--space-3); border-radius: var(--radius-pill); background: var(--surface-2); font-size: var(--text-sm); }
.product-chip--learned { padding-right: var(--space-3); color: var(--ink-2); }
.product-photos { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: var(--space-3); }
.product-photos__item { display: flex; flex-direction: column; gap: var(--space-1); }
.product-photos__primary { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--primary); font-size: var(--text-xs); font-weight: 600; }
.product-photos__actions { display: flex; justify-content: flex-end; }
.product-photos__file { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
.product-chip__remove { display: inline-flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); margin: calc((36px - var(--touch)) / 2) 0; border: 0; background: transparent; color: var(--ink); cursor: pointer; border-radius: var(--radius-pill); }
</style>
