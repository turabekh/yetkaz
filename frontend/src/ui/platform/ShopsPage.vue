<script setup lang="ts">
import { onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../base/AppButton.vue'
import StatusPill from '../base/StatusPill.vue'
import ShopCounters from './ShopCounters.vue'
import { usePlatformStore } from '../../core/stores/platform'
import { errorKey } from '../../core/i18n/errors'
import { shopUrl } from '../../core/domain/shopSlug'

const { t } = useI18n()
const platform = usePlatformStore()
const router = useRouter()

onMounted(() => void platform.loadShops())

function open(id: string) {
  void router.push({ name: 'platform-shop', params: { id } })
}
</script>

<template>
  <section class="platform-page">
    <div class="platform-page__head">
      <h1 class="platform-page__title">{{ t('platform.shops.title') }}</h1>
      <AppButton data-test="shop-new" icon="add" :label="t('platform.shops.new')" @click="router.push({ name: 'platform-shop-new' })" />
    </div>
    <p v-if="platform.listState === 'loading' || platform.listState === 'idle'" data-test="shops-loading" class="platform-muted" role="status">
      {{ t('platform.shops.loading') }}
    </p>
    <div v-else-if="platform.listState === 'error'" data-test="shops-error" class="platform-section">
      <p class="platform-note platform-note--error" role="alert">
        <q-icon name="error_outline" size="20px" />
        <span>{{ t('platform.shops.loadError') }} {{ t(errorKey(platform.listErrorCode ?? 'unknown')) }}</span>
      </p>
      <AppButton data-test="shops-retry" variant="secondary" icon="refresh" :label="t('platform.shops.retry')" @click="platform.loadShops()" />
    </div>
    <p v-else-if="platform.isEmpty" data-test="shops-empty" class="platform-muted">{{ t('platform.shops.empty') }}</p>
    <ul v-else class="shops" data-test="shops-list">
      <li v-for="shop in platform.shops" :key="shop.id" class="platform-section" data-test="shop-row">
        <div class="platform-page__head">
          <a
            class="platform-link shops__name"
            data-test="shop-open"
            :href="router.resolve({ name: 'platform-shop', params: { id: shop.id } }).href"
            @click.prevent="open(shop.id)"
          >
            <span data-test="shop-name">{{ shop.name }}</span>
            <q-icon name="chevron_right" size="20px" />
          </a>
          <StatusPill
            data-test="shop-status"
            :tone="shop.active ? 'done' : 'neutral'"
            :icon="shop.active ? 'check_circle' : 'block'"
            :label="shop.active ? t('platform.shops.active') : t('platform.shops.inactive')"
          />
        </div>
        <p class="platform-muted" data-test="shop-slug">{{ shop.slug }}</p>
        <a
          v-if="shop.default_host"
          class="platform-link"
          data-test="shop-address"
          :href="shopUrl(shop.default_host)"
          target="_blank"
          rel="noopener"
        >
          <q-icon name="open_in_new" size="20px" />
          <span>{{ shop.default_host }}</span>
        </a>
        <p v-else class="platform-muted" data-test="shop-no-address">{{ t('platform.shops.noAddress') }}</p>
        <p v-if="shop.owner_username" class="platform-muted" data-test="shop-owner">{{ t('platform.shops.owner', { username: shop.owner_username }) }}</p>
        <ShopCounters :counts="shop.counts" />
      </li>
    </ul>
  </section>
</template>

<style scoped src="./platform.css"></style>
<style scoped>
.shops { display: flex; flex-direction: column; gap: var(--space-3); margin: 0; padding: 0; list-style: none; }
.shops__name { font-size: var(--text-lg); }
</style>
