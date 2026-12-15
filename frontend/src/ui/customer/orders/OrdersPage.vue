<script setup lang="ts">
import { onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import ReorderAction from '../buyAgain/ReorderAction.vue'
import { orderStatusLook } from '../../../core/domain/orders'
import { useOrdersStore } from '../../../core/stores/orders'
import { useFriendlyDate } from '../../base/friendlyDate'

const { t } = useI18n()
const friendly = useFriendlyDate()
const router = useRouter()
const orders = useOrdersStore()

function goHome() {
  void router.push({ name: 'customer-home' })
}

onMounted(() => void orders.loadList())
</script>

<template>
  <q-page class="orders">
    <h1 class="orders__title">{{ t('orders.title') }}</h1>
    <p v-if="orders.state === 'loading' || orders.state === 'idle'" class="orders__status" role="status" data-test="orders-loading">
      <q-spinner size="20px" />
      <span>{{ t('orders.loading') }}</span>
    </p>
    <div v-else-if="orders.state === 'error'" class="orders__status orders__status--error" role="alert" data-test="orders-error">
      <span>{{ t('orders.loadError') }}</span>
      <AppButton variant="secondary" :label="t('orders.retry')" data-test="orders-retry" @click="orders.loadList()" />
    </div>
    <EmptyState v-else-if="orders.items.length === 0" icon="o_receipt_long" :text="t('orders.empty')" :action-label="t('orders.goShopping')" data-test="orders-empty" @action="goHome" />
    <ul v-else class="orders__list" data-test="orders-list">
      <li v-for="order in orders.items" :key="order.id" class="orders__item">
        <router-link class="orders__row" :to="{ name: 'customer-order', params: { id: order.id } }" data-test="orders-row">
          <span class="orders__line">
            <span class="orders__number">{{ t('orders.number', { number: order.number }) }}</span>
            <MoneyText :amount="order.total" size="md" />
          </span>
          <span class="orders__line">
            <span class="orders__date" data-test="orders-date">{{ friendly(order.placed_at) }}</span>
            <StatusPill :tone="orderStatusLook(order.status).tone" :icon="orderStatusLook(order.status).icon" :label="t(orderStatusLook(order.status).key)" data-test="orders-status" />
          </span>
          <span v-if="(order.unread_messages ?? 0) > 0" class="orders__unread" data-test="orders-unread"><q-icon name="o_chat" size="16px" />{{ t('chat.unread', { n: order.unread_messages }) }}</span>
        </router-link>
        <ReorderAction :order-id="order.id" compact />
      </li>
    </ul>
    <div v-if="orders.state === 'ready' && orders.nextCursor !== null" class="orders__more">
      <p v-if="orders.moreState === 'error'" class="orders__status orders__status--error" role="alert" data-test="orders-more-error">{{ t('orders.moreError') }}</p>
      <AppButton variant="secondary" block :loading="orders.moreState === 'loading'" :label="t('orders.more')" data-test="orders-more" @click="orders.loadMore()" />
    </div>
  </q-page>
</template>

<style scoped>
.orders { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); }
.orders__title { margin: 0; font-size: var(--text-2xl); font-weight: 800; line-height: 32px; }
.orders__status { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.orders__status--error { color: var(--danger); }
.orders__list { display: flex; flex-direction: column; margin: 0; padding: 0 var(--space-1) 0 var(--space-3); list-style: none; background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.orders__item { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; column-gap: var(--space-1); }
.orders__row { display: flex; flex-direction: column; justify-content: center; gap: var(--space-1); min-width: 0; min-height: 64px; padding: var(--space-2) 0; color: var(--ink); text-decoration: none; }
.orders__row:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
.orders__line { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); min-width: 0; }
.orders__number { font-weight: 700; }
.orders__unread { display: inline-flex; align-items: center; gap: var(--space-1); align-self: flex-start; padding: var(--space-1) var(--space-2); border-radius: var(--radius-pill); background: var(--attention-tint); color: var(--attention); font-size: var(--text-sm); font-weight: 700; }
.orders__more { display: flex; flex-direction: column; gap: var(--space-2); }
.orders__item + .orders__item { border-top: 1px solid var(--line); }
.orders__date { font-size: var(--text-sm); color: var(--ink-2); }
</style>
