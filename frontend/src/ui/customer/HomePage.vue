<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import HomeVoice from './voice/HomeVoice.vue'
import CatalogStatus from './catalog/CatalogStatus.vue'
import CategoryTiles from './catalog/CategoryTiles.vue'
import { useCatalogStore } from '../../core/stores/catalog'
import { searchQuery } from '../../core/domain/catalog'
import { addressesPath, customerRegisterPath, customerSignInPath, isCustomer, newAddressPath, ordersListPath } from '../../core/auth/access'
import { useSessionStore } from '../../core/stores/session'
import { useFlagsStore } from '../../core/stores/flags'
import BuyAgainRow from './buyAgain/BuyAgainRow.vue'
import { useAddressOwner } from './address/useAddressOwner'
import { loginPath } from '../../core/auth/access'
import { currentUserAgent, isAndroidShell } from '../../core/androidShell'
import { isInTelegram } from '../../core/telegram'

const { t } = useI18n()
const router = useRouter()
const catalog = useCatalogStore()
const session = useSessionStore()
const flags = useFlagsStore()
const voiceOrders = computed(() => flags.on('voice.orders'))
const query = ref('')
const showStaffLink = !isInTelegram() && !isAndroidShell(currentUserAgent())
const storeName = computed(() => (catalog.homeState === 'ready' ? catalog.home?.store.name || t('catalog.storeFallback') : ''))
const ordersPath = computed(() => (isCustomer(session.roles) ? ordersListPath : customerSignInPath))
const categories = computed(() => catalog.home?.categories ?? [])
const { addresses } = useAddressOwner()
const addressPath = computed(() => (addresses.defaultAddress || (addresses.state === 'ready' && addresses.items.length > 0) ? addressesPath : newAddressPath))
const addressText = computed(() => addresses.defaultAddress?.landmark ?? t('catalog.addAddress'))

function submitSearch() {
  const q = searchQuery(query.value)
  if (q) void router.push({ name: 'customer-search', query: { q } })
}

onMounted(() => {
  if (catalog.homeState !== 'ready') void catalog.loadHome()
})
</script>

<template>
  <q-page class="home">
    <header class="home__head">
      <div class="home__head-text">
        <h1 class="home__store" :class="{ 'home__store--pending': !storeName }" :aria-busy="!storeName" data-test="store-name">{{ storeName }}</h1>
        <router-link :to="addressPath" class="home__address" data-test="address-link">
          <q-icon name="o_place" size="16px" />
          <span class="home__address-text" data-test="address-text">{{ addressText }}</span>
          <q-icon name="o_expand_more" size="14px" data-test="address-chevron" />
        </router-link>
      </div>
      <router-link :to="ordersPath" class="home__orders" :aria-label="t('catalog.myOrders')" data-test="orders-link">
        <q-icon name="o_receipt_long" size="22px" />
      </router-link>
    </header>

    <form class="home__search" role="search" data-test="search-form" @submit.prevent="submitSearch">
      <q-icon name="o_search" size="20px" class="home__search-icon" />
      <input v-model="query" type="search" enterkeyhint="search" class="home__search-input" :aria-label="t('catalog.search')" :placeholder="t('catalog.search')" data-test="search-input">
    </form>

    <section v-if="session.status === 'signed_out'" class="home__join" data-test="home-join">
      <div class="home__join-text">
        <h2 class="home__join-title">{{ t('catalog.joinTitle') }}</h2>
        <p class="home__join-hint">{{ voiceOrders ? t('catalog.joinHint') : t('catalog.joinHintNoVoice') }}</p>
      </div>
      <div class="home__join-actions">
        <router-link :to="customerSignInPath" class="home__join-btn home__join-btn--primary" data-test="home-sign-in">
          <q-icon name="o_login" size="20px" />
          <span>{{ t('account.signIn') }}</span>
        </router-link>
        <router-link :to="customerRegisterPath" class="home__join-btn" data-test="home-register">
          <q-icon name="o_person_add" size="20px" />
          <span>{{ t('account.register') }}</span>
        </router-link>
      </div>
    </section>

    <section v-if="voiceOrders" class="home__mic" data-test="mic-block">
      <HomeVoice />
      <div class="home__mic-text">
        <h2 class="home__mic-title">{{ t('catalog.micTitle') }}</h2>
        <p class="home__mic-hint">{{ t('catalog.micHint') }}</p>
      </div>
    </section>

    <BuyAgainRow />

    <section class="home__section" data-test="categories">
      <h2 class="home__section-title">{{ t('catalog.categories') }}</h2>
      <CatalogStatus :state="catalog.homeState" :empty="categories.length === 0" :empty-text="t('catalog.noCategories')" @retry="catalog.loadHome()">
        <CategoryTiles :tiles="categories" />
      </CatalogStatus>
    </section>

    <router-link v-if="showStaffLink" :to="loginPath" class="home__staff" data-test="staff-sign-in-link">
      <q-icon name="o_badge" size="18px" />
      <span>{{ t('customerNav.staffSignIn') }}</span>
    </router-link>
  </q-page>
</template>

<style scoped>
.home { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-3) var(--space-4) var(--space-5); }
.home__head { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); }
.home__head-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.home__store--pending { min-height: 26px; min-width: 160px; border-radius: var(--radius-sm); background: var(--surface-2); }
.home__orders { display: flex; align-items: center; justify-content: center; flex: 0 0 auto; width: var(--touch); height: var(--touch); border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); }
.home__orders:focus-visible { outline: 2px solid var(--primary); }
.home__store { margin: 0; font-size: var(--text-xl); font-weight: 800; line-height: 26px; }
.home__address { display: inline-flex; align-items: center; gap: var(--space-1); min-height: var(--touch); font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); text-decoration: none; align-self: flex-start; }
.home__address:focus-visible { outline: 2px solid var(--primary); }
.home__address-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 220px; }
.home__mic { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-3) var(--space-4); border-radius: var(--radius-lg); background: var(--primary); color: var(--ink-inverse); }
.home__mic :deep(.mic__caption) { color: var(--ink-inverse); }
.home__mic-text { display: flex; flex-direction: column; gap: var(--space-1); }
.home__mic-title { margin: 0; font-size: var(--text-lg); font-weight: 800; line-height: 22px; }
.home__mic-hint { margin: 0; font-size: var(--text-sm); line-height: 19px; }
.home__search { position: relative; }
.home__search-icon { position: absolute; left: var(--space-3); top: 14px; color: var(--ink-2); }
.home__search-input { width: 100%; height: var(--touch); box-sizing: border-box; padding: 0 var(--space-3) 0 44px; border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-md); }
.home__search-input:focus-visible { outline: 2px solid var(--primary); }
.home__section { display: flex; flex-direction: column; gap: var(--space-3); }
.home__section-title { margin: 0; font-size: var(--text-lg); font-weight: 700; line-height: 24px; }
.home__join { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.home__join-text { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; flex: 1 1 220px; }
.home__join-title { margin: 0; font-size: var(--text-md); font-weight: 700; line-height: 20px; }
.home__join-hint { margin: 0; font-size: var(--text-sm); line-height: 19px; color: var(--ink-2); }
.home__join-actions { display: flex; flex-wrap: wrap; gap: var(--space-2); flex: 1 1 260px; justify-content: flex-end; }
.home__join-btn { display: inline-flex; flex: 1 1 0; align-items: center; justify-content: center; gap: var(--space-2); min-height: 44px; padding: 0 var(--space-3); font-size: var(--text-sm); border: 1px solid var(--primary); border-radius: var(--radius-md); background: var(--surface); color: var(--primary); font-weight: 700; text-decoration: none; white-space: nowrap; }
.home__join-btn--primary { background: var(--primary); color: var(--ink-inverse); }
.home__join-btn:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.home__join-actions { flex-wrap: nowrap; }
.home__staff { display: inline-flex; align-items: center; justify-content: center; gap: var(--space-2); align-self: center; min-height: var(--touch); padding: 0 var(--space-3); color: var(--ink-2); font-size: var(--text-sm); font-weight: 600; text-decoration: none; }
.home__staff:focus-visible { outline: 2px solid var(--primary); }
@media (max-width: 480px) {
  .home__join-hint { display: none; }
}
</style>
