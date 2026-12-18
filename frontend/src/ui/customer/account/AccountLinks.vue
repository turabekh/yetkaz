<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { addressesPath, loginPath, ordersListPath } from '../../../core/auth/access'
import { currentUserAgent, isAndroidShell } from '../../../core/androidShell'
import { isInTelegram } from '../../../core/telegram'

const { t } = useI18n()
const showStaffLink = !isInTelegram() && !isAndroidShell(currentUserAgent())
</script>

<template>
  <nav class="account-links" :aria-label="t('customerNav.profile')" data-test="account-links">
    <router-link :to="addressesPath" class="account-links__row" data-test="account-addresses-link">
      <q-icon name="o_place" size="22px" />
      <span class="account-links__text">{{ t('address.listTitle') }}</span>
      <q-icon name="o_chevron_right" size="20px" class="account-links__chevron" />
    </router-link>
    <router-link :to="ordersListPath" class="account-links__row" data-test="account-orders-link">
      <q-icon name="o_receipt_long" size="22px" />
      <span class="account-links__text">{{ t('orders.myOrders') }}</span>
      <q-icon name="o_chevron_right" size="20px" class="account-links__chevron" />
    </router-link>
    <router-link to="/share" class="account-links__row" data-test="account-share-link">
      <q-icon name="o_qr_code_2" size="22px" />
      <span class="account-links__text">{{ t('share.open') }}</span>
      <q-icon name="o_chevron_right" size="20px" class="account-links__chevron" />
    </router-link>
    <router-link v-if="showStaffLink" :to="loginPath" class="account-links__row account-links__row--quiet" data-test="staff-sign-in-link">
      <q-icon name="o_badge" size="22px" />
      <span class="account-links__text">{{ t('customerNav.staffSignIn') }}</span>
      <q-icon name="o_chevron_right" size="20px" class="account-links__chevron" />
    </router-link>
  </nav>
</template>

<style scoped>
.account-links { display: flex; flex-direction: column; padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.account-links__row { display: flex; align-items: center; gap: var(--space-3); min-height: var(--touch); color: var(--ink); font-weight: 600; text-decoration: none; }
.account-links__row + .account-links__row { border-top: 1px solid var(--line); }
.account-links__row--quiet { color: var(--ink-2); font-size: var(--text-sm); }
.account-links__row:focus-visible { outline: 2px solid var(--primary); }
.account-links__text { flex: 1 1 auto; min-width: 0; }
.account-links__chevron { color: var(--ink-2); }
</style>
