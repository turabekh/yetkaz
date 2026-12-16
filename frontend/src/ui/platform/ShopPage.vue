<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import AppButton from '../base/AppButton.vue'
import StatusPill from '../base/StatusPill.vue'
import ShopCounters from './ShopCounters.vue'
import PlatformPasswordField from './PlatformPasswordField.vue'
import { useFriendlyDate } from '../base/friendlyDate'
import { usePlatformStore, type PlatformAction } from '../../core/stores/platform'
import { errorKey } from '../../core/i18n/errors'
import { shopUrl } from '../../core/domain/shopSlug'

const { t } = useI18n()
const platform = usePlatformStore()
const route = useRoute()
const friendly = useFriendlyDate()

const id = computed(() => String(route.params.id))
const shop = computed(() => platform.shopById(id.value))
const credentials = computed(() => (platform.credentials?.shopId === id.value ? platform.credentials : null))
const name = ref('')
const confirmingOff = ref(false)
const newDomain = ref('')
const domainTried = ref(false)
const newPassword = ref('')
const passwordTried = ref(false)
const copyState = ref<'idle' | 'copied' | 'failed'>('idle')

const nameChanged = computed(() => shop.value !== null && name.value.trim() !== '' && name.value.trim() !== shop.value.name)
const customDomains = computed(() => shop.value?.domains.filter((domain) => domain.host !== shop.value?.default_host) ?? [])

function errorFor(action: PlatformAction): string {
  return platform.errorAction === action && platform.errorCode ? t(errorKey(platform.errorCode)) : ''
}

watch(
  () => shop.value?.name,
  (value) => {
    if (value !== undefined) name.value = value
  },
  { immediate: true }
)

onMounted(() => {
  platform.clearError()
  platform.passwordSavedFor = null
  if (!shop.value || platform.listState !== 'ready') void platform.loadShops()
})

onBeforeUnmount(() => platform.forgetCredentials())

async function saveName() {
  if (!nameChanged.value) return
  await platform.updateShop(id.value, { name: name.value.trim() })
}

async function setActive(active: boolean) {
  const ok = await platform.updateShop(id.value, { active })
  if (ok) confirmingOff.value = false
}

async function addDomain() {
  const host = newDomain.value.trim()
  if (host === '') {
    domainTried.value = true
    return
  }
  domainTried.value = false
  if (await platform.addDomain(id.value, host)) newDomain.value = ''
}

async function changePassword() {
  if (newPassword.value === '') {
    passwordTried.value = true
    return
  }
  passwordTried.value = false
  if (await platform.setOwnerPassword(id.value, newPassword.value)) newPassword.value = ''
}

async function copyCredentials() {
  if (!credentials.value) return
  try {
    await globalThis.navigator.clipboard.writeText(
      t('platform.shop.credentialsText', { username: credentials.value.username, password: credentials.value.password })
    )
    copyState.value = 'copied'
  } catch {
    copyState.value = 'failed'
  }
}
</script>

<template>
  <section class="platform-page">
    <router-link class="platform-link" data-test="shop-back" :to="{ name: 'platform-shops' }">
      <q-icon name="arrow_back" size="20px" />
      <span>{{ t('platform.form.back') }}</span>
    </router-link>
    <p v-if="!shop && (platform.listState === 'loading' || platform.listState === 'idle')" data-test="shop-loading" class="platform-muted" role="status">
      {{ t('platform.shops.loading') }}
    </p>
    <div v-else-if="!shop && platform.listState === 'error'" data-test="shop-load-error" class="platform-section">
      <p class="platform-note platform-note--error" role="alert">
        <q-icon name="error_outline" size="20px" />
        <span>{{ t('platform.shops.loadError') }}</span>
      </p>
      <AppButton variant="secondary" icon="refresh" :label="t('platform.shops.retry')" @click="platform.loadShops()" />
    </div>
    <p v-else-if="!shop" data-test="shop-not-found" class="platform-note platform-note--error" role="alert">
      <q-icon name="error_outline" size="20px" />
      <span>{{ t('platform.shop.notFound') }}</span>
    </p>
    <template v-else>
      <div v-if="credentials" class="platform-section" data-test="shop-credentials">
        <h2 class="platform-section__title">{{ t('platform.shop.credentialsTitle') }}</h2>
        <p class="platform-note platform-note--warn" role="alert">
          <q-icon name="warning_amber" size="20px" />
          <span>{{ t('platform.shop.credentialsWarning') }}</span>
        </p>
        <pre class="shop__credentials" data-test="shop-credentials-text">{{ t('platform.shop.credentialsText', { username: credentials.username, password: credentials.password }) }}</pre>
        <p v-if="copyState !== 'idle'" data-test="shop-credentials-copy-state" class="platform-muted" role="status">
          {{ copyState === 'copied' ? t('platform.shop.copied') : t('platform.shop.copyFailed') }}
        </p>
        <div class="platform-field__row">
          <AppButton data-test="shop-credentials-copy" icon="content_copy" :label="t('platform.shop.copy')" @click="copyCredentials" />
          <AppButton data-test="shop-credentials-dismiss" variant="quiet" :label="t('platform.shop.dismiss')" @click="platform.forgetCredentials()" />
        </div>
      </div>

      <div class="platform-section">
        <div class="platform-page__head">
          <p class="platform-muted" data-test="shop-slug">{{ shop.slug }}</p>
          <StatusPill
            data-test="shop-status"
            :tone="shop.active ? 'done' : 'neutral'"
            :icon="shop.active ? 'check_circle' : 'block'"
            :label="shop.active ? t('platform.shops.active') : t('platform.shops.inactive')"
          />
        </div>
        <div class="platform-field">
          <label class="platform-field__label" for="shop-detail-name">{{ t('platform.shop.name') }}</label>
          <span class="platform-field__row">
            <input id="shop-detail-name" v-model="name" data-test="shop-detail-name" class="platform-input" autocomplete="off" @keydown.enter.prevent="saveName">
            <AppButton
              data-test="shop-save-name"
              :label="t('platform.shop.saveName')"
              :loading="platform.pending.update"
              :disabled="!nameChanged || platform.pending.update"
              @click="saveName"
            />
          </span>
        </div>
        <AppButton
          v-if="!shop.active"
          data-test="shop-activate"
          variant="secondary"
          icon="play_circle"
          :label="t('platform.shop.activate')"
          :loading="platform.pending.update"
          @click="setActive(true)"
        />
        <AppButton
          v-else-if="!confirmingOff"
          data-test="shop-deactivate"
          variant="secondary"
          icon="block"
          :label="t('platform.shop.deactivate')"
          @click="confirmingOff = true"
        />
        <div v-else class="platform-field" data-test="shop-deactivate-confirm">
          <p class="platform-note platform-note--warn" role="alert">
            <q-icon name="warning_amber" size="20px" />
            <span>{{ t('platform.shop.deactivateWarning') }}</span>
          </p>
          <div class="platform-field__row">
            <AppButton
              data-test="shop-deactivate-yes"
              variant="danger"
              :label="t('platform.shop.confirmDeactivate')"
              :loading="platform.pending.update"
              @click="setActive(false)"
            />
            <AppButton data-test="shop-deactivate-cancel" variant="quiet" :label="t('platform.shop.cancel')" @click="confirmingOff = false" />
          </div>
        </div>
        <p v-if="errorFor('update')" data-test="shop-update-error" class="platform-note platform-note--error" role="alert">
          <q-icon name="error_outline" size="20px" />
          <span>{{ errorFor('update') }}</span>
        </p>
      </div>

      <div class="platform-section">
        <h2 class="platform-section__title">{{ t('platform.shop.addresses') }}</h2>
        <div v-if="shop.default_host" class="platform-field__row">
          <a class="platform-link" data-test="shop-default-address" :href="shopUrl(shop.default_host)" target="_blank" rel="noopener">
            <q-icon name="open_in_new" size="20px" />
            <span>{{ shop.default_host }}</span>
          </a>
          <StatusPill tone="info" icon="home" :label="t('platform.shop.defaultAddress')" />
        </div>
        <div v-for="domain in customDomains" :key="domain.id" class="platform-field__row" data-test="shop-domain">
          <a class="platform-link shop__domain" :href="shopUrl(domain.host)" target="_blank" rel="noopener">
            <q-icon name="open_in_new" size="20px" />
            <span>{{ domain.host }}</span>
          </a>
          <button
            type="button"
            class="platform-icon-button"
            data-test="shop-domain-remove"
            :disabled="platform.pending.domain"
            :aria-label="t('platform.shop.removeDomain', { host: domain.host })"
            @click="platform.removeDomain(shop.id, domain.id)"
          >
            <q-icon name="delete_outline" size="24px" />
          </button>
        </div>
        <div class="platform-field">
          <label class="platform-field__label" for="shop-new-domain">{{ t('platform.shop.newDomain') }}</label>
          <span class="platform-field__row">
            <input
              id="shop-new-domain"
              v-model="newDomain"
              data-test="shop-new-domain"
              class="platform-input"
              inputmode="url"
              autocomplete="off"
              autocapitalize="none"
              spellcheck="false"
              @keydown.enter.prevent="addDomain"
            >
            <AppButton
              data-test="shop-domain-add"
              variant="secondary"
              icon="add"
              :label="t('platform.shop.addDomain')"
              :loading="platform.pending.domain"
              @click="addDomain"
            />
          </span>
          <span class="platform-field__hint" data-test="shop-domain-help">{{ t('platform.shop.domainHelp') }}</span>
          <span v-if="domainTried && newDomain.trim() === ''" data-test="shop-domain-missing" class="platform-field__error" role="alert">{{ t('platform.shop.needDomain') }}</span>
          <span v-if="errorFor('domain')" data-test="shop-domain-error" class="platform-field__error" role="alert">{{ errorFor('domain') }}</span>
        </div>
      </div>

      <div class="platform-section">
        <h2 class="platform-section__title">{{ t('platform.shop.ownerPasswordTitle') }}</h2>
        <p v-if="shop.owner_username" class="platform-muted" data-test="shop-owner">{{ t('platform.shops.owner', { username: shop.owner_username }) }}</p>
        <PlatformPasswordField id="shop-owner-new-password" v-model="newPassword" :label="t('platform.shop.newPassword')" autocomplete="new-password" generate />
        <span v-if="passwordTried && newPassword === ''" data-test="shop-password-missing" class="platform-field__error" role="alert">{{ t('platform.shop.needPassword') }}</span>
        <p v-if="errorFor('ownerPassword')" data-test="shop-password-error" class="platform-note platform-note--error" role="alert">
          <q-icon name="error_outline" size="20px" />
          <span>{{ errorFor('ownerPassword') }}</span>
        </p>
        <p v-if="platform.passwordSavedFor === shop.id" data-test="shop-password-saved" class="platform-note platform-note--ok" role="status">
          <q-icon name="check_circle" size="20px" />
          <span>{{ t('platform.shop.passwordSaved') }}</span>
        </p>
        <AppButton
          data-test="shop-password-save"
          variant="secondary"
          icon="key"
          :label="t('platform.shop.confirmPassword')"
          :loading="platform.pending.ownerPassword"
          @click="changePassword"
        />
      </div>

      <div class="platform-section">
        <h2 class="platform-section__title">{{ t('platform.shop.counters') }}</h2>
        <ShopCounters :counts="shop.counts" />
        <p class="platform-muted" data-test="shop-created">{{ t('platform.shop.created', { date: friendly(shop.created_at) }) }}</p>
      </div>
    </template>
  </section>
</template>

<style scoped src="./platform.css"></style>
<style scoped>
.shop__credentials { margin: 0; padding: var(--space-3); border-radius: var(--radius-sm); background: var(--surface-2); font-family: var(--font-mono); font-size: var(--text-lg); white-space: pre-wrap; overflow-wrap: anywhere; user-select: all; }
.shop__domain { flex: 1; min-width: 0; }
</style>
