<script setup lang="ts">
import { computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import type { StockMovement } from '../../../core/api/stockOverview'
import { formatAuditTime } from '../../../core/domain/audit'
import { documentMessage, movementTypes, qtyText, showsUnit, signedQtyText } from '../../../core/domain/stockOverview'
import { useProductHistoryStore } from '../../../core/stores/stockOverview'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const store = useProductHistoryStore()

const productId = computed(() => String(route.params.productId ?? ''))
const unit = computed(() => (store.product ? t(`stockOverview.units.${store.product.unit}`) : ''))
const title = computed(() => {
  const product = store.product
  if (!product) return t('productHistory.title')
  return locale.value === 'ru' ? product.name_ru || product.name_uz : product.name_uz
})

function qty(value: string, signed = false): string {
  const text = signed ? signedQtyText(value) : qtyText(value)
  if (!store.product || !showsUnit(value, store.product.unit)) return text
  return t('stockOverview.qty', { qty: text, unit: unit.value })
}

function typeLabel(movement: StockMovement): string {
  const known = (movementTypes as readonly string[]).includes(movement.type)
  return t(`productHistory.types.${known ? movement.type : 'other'}`)
}

function documentLabel(movement: StockMovement): string {
  const message = documentMessage(movement.document)
  return t(message.key, message.params)
}

watch(productId, (id) => {
  if (id) void store.load(id)
}, { immediate: true })
</script>

<template>
  <q-page class="history-page">
    <AdminPageHeader :title="title" :intro="t('productHistory.title')">
      <template #action>
        <AppButton variant="quiet" icon="o_arrow_back" :label="t('productHistory.back')" data-test="history-back" @click="router.push({ name: 'admin-stock' })" />
      </template>
    </AdminPageHeader>
    <p v-if="store.product" class="history-page__on-hand" data-test="history-on-hand">{{ t('productHistory.onHand', { qty: qty(store.product.on_hand) }) }}</p>

    <p v-if="store.state === 'loading' || store.state === 'idle'" class="history-page__muted" data-test="history-loading">
      <q-spinner size="20px" />
      <span>{{ t('productHistory.loading') }}</span>
    </p>
    <div v-else-if="store.state === 'error'" class="history-page__error" role="alert" data-test="history-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('productHistory.loadError') }}</span>
      <AppButton variant="secondary" :label="t('productHistory.retry')" @click="store.load(productId)" />
    </div>
    <EmptyState v-else-if="store.items.length === 0" :text="t('productHistory.empty')" data-test="history-empty" />
    <ul v-else class="history-page__list">
      <li v-for="movement in store.items" :key="movement.id" class="history-page__row" data-test="history-row">
        <div class="history-page__line">
          <strong data-test="history-type">{{ typeLabel(movement) }}</strong>
          <span class="history-page__qty" :class="{ 'history-page__qty--down': movement.qty.startsWith('-') }" data-test="history-qty">{{ qty(movement.qty, true) }}</span>
        </div>
        <div class="history-page__line history-page__muted">
          <span data-test="history-date">{{ formatAuditTime(movement.created_at, locale) }}</span>
          <span>
            <span>{{ t('productHistory.balance') }}</span>
            <strong class="history-page__balance" data-test="history-balance">{{ qty(movement.balance_after) }}</strong>
          </span>
        </div>
        <div class="history-page__line history-page__muted">
          <span data-test="history-user">{{ movement.user?.username ?? t('productHistory.system') }}</span>
          <router-link v-if="movement.document.link" :to="movement.document.link" class="history-page__doc" data-test="history-document">{{ documentLabel(movement) }}</router-link>
          <span v-else data-test="history-document">{{ documentLabel(movement) }}</span>
        </div>
        <p v-if="movement.note" class="history-page__note" data-test="history-note">{{ movement.note }}</p>
      </li>
    </ul>
    <p v-if="store.moreFailed" class="history-page__error" role="alert" data-test="history-more-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('productHistory.loadMoreError') }}</span>
    </p>
    <AppButton v-if="store.state === 'ready' && store.nextCursor !== null" variant="secondary" block :label="t('productHistory.loadMore')" :loading="store.loadingMore" :disabled="store.loadingMore" data-test="history-more" @click="store.loadMore()" />
  </q-page>
</template>

<style scoped>
.history-page { padding: var(--space-6); display: flex; flex-direction: column; gap: var(--space-4); max-width: 760px; }
.history-page__on-hand { margin: 0; font-size: var(--text-lg); font-weight: 800; font-variant-numeric: tabular-nums; }
.history-page__muted, .history-page__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.history-page__muted { color: var(--ink-2); font-size: var(--text-sm); }
.history-page__error { color: var(--danger); }
.history-page__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.history-page__row { display: flex; flex-direction: column; gap: var(--space-1); min-height: 56px; padding: var(--space-3); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); }
.history-page__line { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.history-page__qty, .history-page__balance { font-variant-numeric: tabular-nums; font-weight: 700; }
.history-page__qty { color: var(--primary); }
.history-page__qty--down { color: var(--danger); }
.history-page__balance { color: var(--ink); margin-left: var(--space-1); }
.history-page__doc { color: var(--primary); font-weight: 700; min-height: var(--touch); display: inline-flex; align-items: center; }
.history-page__note { margin: 0; font-size: var(--text-sm); color: var(--ink); }
@media (max-width: 599px) { .history-page { padding: var(--space-4); } }
</style>
