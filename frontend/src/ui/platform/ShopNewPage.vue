<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../base/AppButton.vue'
import PlatformPasswordField from './PlatformPasswordField.vue'
import { usePlatformStore } from '../../core/stores/platform'
import { errorKey, fieldErrorKey } from '../../core/i18n/errors'
import { platformConflictField, shopAddressPreview, shopSlugMaxLength, suggestShopSlug } from '../../core/domain/shopSlug'

type Field = 'name' | 'slug' | 'owner_username' | 'owner_password' | 'domains'

const { t } = useI18n()
const platform = usePlatformStore()
const router = useRouter()

const name = ref('')
const slug = ref('')
const slugEdited = ref(false)
const ownerUsername = ref('')
const ownerPassword = ref('')
const domain = ref('')
const tried = ref(false)
const form = ref<HTMLFormElement | null>(null)

const failed = computed(() => platform.errorAction === 'create' && platform.errorCode !== null)
const conflict = computed(() => (failed.value ? platformConflictField(platform.errorCode) : null))
const preview = computed(() => shopAddressPreview(slug.value, platform.shops))
const missing = computed<Field | null>(() => {
  if (name.value.trim() === '') return 'name'
  if (slug.value.trim() === '') return 'slug'
  if (ownerUsername.value.trim() === '') return 'owner_username'
  if (ownerPassword.value === '') return 'owner_password'
  return null
})
const hasFieldErrors = computed(() => failed.value && (conflict.value !== null || Object.keys(platform.fieldErrors).length > 0))
const generalError = computed(() => (failed.value && !hasFieldErrors.value && platform.errorCode ? t(errorKey(platform.errorCode)) : ''))

function fieldError(field: Field): string {
  if (!failed.value) return ''
  if (conflict.value === field && platform.errorCode) return t(errorKey(platform.errorCode))
  const serverKey: Record<Field, string> = { name: 'name', slug: 'slug', owner_username: 'owner_username', owner_password: 'password', domains: 'host' }
  const code = platform.fieldErrors[field] ?? platform.fieldErrors[serverKey[field]]
  return code ? t(fieldErrorKey(code)) : ''
}

watch(name, (value) => {
  if (!slugEdited.value) slug.value = suggestShopSlug(value)
})

onMounted(() => {
  platform.clearError()
  if (platform.listState === 'idle') void platform.loadShops()
})

function onSlugInput() {
  slugEdited.value = true
}

async function submit() {
  if (missing.value) {
    tried.value = true
    form.value?.querySelector<HTMLElement>(`[data-test="shop-${missing.value}"]`)?.focus()
    return
  }
  const host = domain.value.trim()
  const shop = await platform.createShop({
    slug: slug.value.trim(),
    name: name.value.trim(),
    owner_username: ownerUsername.value.trim(),
    owner_password: ownerPassword.value,
    ...(host ? { domains: [host] } : {})
  })
  if (!shop) return
  ownerPassword.value = ''
  await router.replace({ name: 'platform-shop', params: { id: shop.id } })
}
</script>

<template>
  <form ref="form" class="platform-page" novalidate @submit.prevent="submit">
    <router-link class="platform-link" data-test="shop-new-back" :to="{ name: 'platform-shops' }">
      <q-icon name="arrow_back" size="20px" />
      <span>{{ t('platform.form.back') }}</span>
    </router-link>
    <h1 class="platform-page__title">{{ t('platform.form.title') }}</h1>
    <div class="platform-field">
      <label class="platform-field__label" for="shop-name">{{ t('platform.form.name') }}</label>
      <input id="shop-name" v-model="name" data-test="shop-name" class="platform-input" autocomplete="off">
      <span v-if="fieldError('name')" data-test="shop-name-error" class="platform-field__error" role="alert">{{ fieldError('name') }}</span>
    </div>
    <div class="platform-field">
      <label class="platform-field__label" for="shop-slug">{{ t('platform.form.slug') }}</label>
      <input
        id="shop-slug"
        v-model="slug"
        data-test="shop-slug"
        class="platform-input"
        autocomplete="off"
        autocapitalize="none"
        spellcheck="false"
        :maxlength="shopSlugMaxLength"
        @input="onSlugInput"
      >
      <span class="platform-field__hint">{{ t('platform.form.slugHint') }}</span>
      <span v-if="preview" data-test="shop-address-preview" class="platform-field__hint">{{ t('platform.form.address', { host: preview }) }}</span>
      <span v-if="fieldError('slug')" data-test="shop-slug-error" class="platform-field__error" role="alert">{{ fieldError('slug') }}</span>
    </div>
    <div class="platform-field">
      <label class="platform-field__label" for="shop-owner_username">{{ t('platform.form.ownerUsername') }}</label>
      <input
        id="shop-owner_username"
        v-model="ownerUsername"
        data-test="shop-owner_username"
        class="platform-input"
        autocomplete="off"
        autocapitalize="none"
        spellcheck="false"
      >
      <span v-if="fieldError('owner_username')" data-test="shop-owner_username-error" class="platform-field__error" role="alert">{{ fieldError('owner_username') }}</span>
    </div>
    <PlatformPasswordField
      id="shop-owner_password"
      v-model="ownerPassword"
      :label="t('platform.form.ownerPassword')"
      autocomplete="new-password"
      generate
      :error="fieldError('owner_password')"
    />
    <div class="platform-field">
      <label class="platform-field__label" for="shop-domains">{{ t('platform.form.domain') }}</label>
      <input
        id="shop-domains"
        v-model="domain"
        data-test="shop-domains"
        class="platform-input"
        inputmode="url"
        autocomplete="off"
        autocapitalize="none"
        spellcheck="false"
      >
      <span class="platform-field__hint">{{ t('platform.shop.domainHelp') }}</span>
      <span v-if="fieldError('domains')" data-test="shop-domains-error" class="platform-field__error" role="alert">{{ fieldError('domains') }}</span>
    </div>
    <p v-if="generalError" data-test="shop-new-error" class="platform-note platform-note--error" role="alert">
      <q-icon name="error_outline" size="20px" />
      <span>{{ generalError }}</span>
    </p>
    <p v-if="tried && missing" data-test="shop-new-missing" class="platform-note platform-note--error" role="alert">
      <q-icon name="error_outline" size="20px" />
      <span>{{ t(`platform.form.need.${missing}`) }}</span>
    </p>
    <div class="platform-actions">
      <AppButton
        data-test="shop-new-submit"
        type="submit"
        size="lg"
        block
        icon="add_business"
        :label="t('platform.form.submit')"
        :loading="platform.pending.create"
        :disabled="platform.pending.create"
      />
    </div>
  </form>
</template>

<style scoped src="./platform.css"></style>
