<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { usePickQueueStore } from '../../../core/stores/picking'
import { useOutgoingOrdersStore } from '../../../core/stores/outgoingOrders'
import { useSessionStore } from '../../../core/stores/session'
import { minutesSince } from '../../../core/domain/picking'
import { formatElapsed } from '../../../core/domain/elapsed'
import { telLink } from '../../../core/domain/adminOrders'
import { startVisiblePolling } from '../../../core/polling'
import { translateErrorCode } from '../../../core/i18n/errors'
import type { OutgoingItem } from '../../../core/api/picking'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'

const { t } = useI18n()
const router = useRouter()
const store = usePickQueueStore()
const outgoing = useOutgoingOrdersStore()
const session = useSessionStore()
const myId = computed(() => session.me?.id ?? null)
const now = ref(Date.now())
const refreshMs = 30000
let stopPolling: (() => void) | null = null

const outgoingLoading = computed(() => outgoing.state === 'loading' || outgoing.state === 'idle')
const outgoingFailed = computed(() => outgoing.state === 'error')
const chips = computed(() => [
  { id: 'orders-to-pick', label: t('staffOrders.toPick'), count: store.items.length, test: 'orders-chip-pick' },
  { id: 'orders-to-send', label: t('staffOrders.toSend'), count: outgoing.toSend.length, test: 'orders-chip-send' },
  { id: 'orders-on-the-way', label: t('staffOrders.onTheWay'), count: outgoing.onTheWay.length, test: 'orders-chip-way' }
])

function tick() {
  now.value = Date.now()
  void store.refresh(myId.value)
  void outgoing.refresh()
}

function slipPath(id: string) {
  return `/staff/picking/${id}/slip`
}

function onTheWay(item: OutgoingItem) {
  return item.delivery?.status === 'picked_up' || item.status === 'out_for_delivery'
}

function age(iso: string) {
  return formatElapsed(t, minutesSince(iso, now.value))
}

function openWay(event: MouseEvent, id: string) {
  const target = event.target as Element | null
  if (target?.closest('a, button')) return
  void router.push(slipPath(id))
}

function scrollTo(id: string) {
  const target = globalThis.document?.getElementById(id)
  if (typeof target?.scrollIntoView === 'function') target.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

async function take(id: string) {
  const list = await store.claim(id)
  if (list) await router.push(`/staff/picking/${list.id}`)
}

onMounted(() => {
  void store.load(myId.value)
  void outgoing.load()
  stopPolling = startVisiblePolling(tick, refreshMs)
})
onBeforeUnmount(() => {
  if (stopPolling) stopPolling()
})
</script>

<template>
  <q-page class="pick-queue">
    <h1 class="pick-queue__title" data-test="orders-title">{{ t('staffOrders.title') }}</h1>
    <nav class="pick-queue__chips" :aria-label="t('staffOrders.sections')" data-test="orders-chips">
      <button v-for="chip in chips" :key="chip.id" type="button" class="pick-queue__chip" :aria-controls="chip.id" :data-test="chip.test" @click="scrollTo(chip.id)">
        <span>{{ chip.label }}</span>
        <span class="pick-queue__count">{{ chip.count }}</span>
      </button>
    </nav>

    <section id="orders-to-pick" class="pick-queue__section" data-test="orders-section-pick">
      <h2 class="pick-queue__heading"><span>{{ t('staffOrders.toPick') }}</span><span class="pick-queue__count" data-test="orders-count-pick">{{ store.items.length }}</span></h2>
      <p v-if="store.errorCode" class="pick-queue__error" role="alert" data-test="pick-queue-error">{{ translateErrorCode(t, store.errorCode) }}</p>
      <p v-if="store.state === 'loading'" class="pick-queue__muted" data-test="pick-queue-loading">{{ t('picking.loading') }}</p>
      <div v-else-if="store.state === 'error'" data-test="pick-queue-load-error">
        <p>{{ t('picking.loadError') }}</p>
        <AppButton variant="secondary" :label="t('picking.retry')" @click="store.load(myId)" />
      </div>
      <p v-else-if="store.items.length === 0" class="pick-queue__muted" data-test="pick-queue-empty">{{ t('picking.empty') }}</p>
      <ul v-else class="pick-queue__list">
        <li v-for="item in store.items" :key="item.id" class="pick-queue__row" data-test="pick-queue-row">
          <div class="pick-queue__main">
            <span class="pick-queue__number" data-test="pick-queue-line">{{ t('staffOrders.pickLine', { number: item.number, done: item.picked_count, total: item.item_count }) }}</span>
            <span class="pick-queue__facts">
              <span class="pick-queue__fact" :title="t('picking.minutesAgo', { time: age(item.placed_at) })" data-test="pick-queue-age"><q-icon name="o_schedule" size="16px" /><span>{{ age(item.placed_at) }}</span></span>
              <span v-if="item.picker && item.picker.id === myId" class="pick-queue__mine" data-test="pick-queue-mine">{{ t('picking.mine') }}</span>
              <span v-else-if="item.picker" class="pick-queue__meta">{{ item.picker.name ? t('picking.takenBy', { name: item.picker.name }) : t('picking.takenBySomeone') }}</span>
              <span v-if="item.status === 'awaiting_customer'" class="pick-queue__await" data-test="pick-queue-awaiting"><q-icon name="hourglass_empty" size="16px" />{{ t('picking.awaitingBadge') }}</span>
            </span>
          </div>
          <AppButton
            :label="item.picker && item.picker.id === myId ? t('picking.open') : t('picking.claim')"
            :loading="store.claimingId === item.id"
            :disabled="store.claimingId !== null"
            :data-test="`pick-claim-${item.id}`"
            @click="take(item.id)"
          />
        </li>
      </ul>
    </section>

    <section id="orders-to-send" class="pick-queue__section" :class="{ 'pick-queue__section--urgent': outgoing.toSend.length > 0 }" data-test="orders-section-send">
      <h2 class="pick-queue__heading">
        <q-icon v-if="outgoing.toSend.length > 0" name="o_priority_high" size="20px" />
        <span>{{ t('staffOrders.toSend') }}</span><span class="pick-queue__count" data-test="orders-count-send">{{ outgoing.toSend.length }}</span>
      </h2>
      <p v-if="outgoingLoading" class="pick-queue__muted" role="status" data-test="orders-send-loading">{{ t('picking.loading') }}</p>
      <div v-else-if="outgoingFailed" class="pick-queue__inline-error" role="alert" data-test="orders-send-error">
        <p><q-icon name="o_error" size="20px" /><span>{{ t('staffOrders.outgoingError') }}</span></p>
        <AppButton variant="secondary" :label="t('picking.retry')" data-test="orders-send-retry" @click="outgoing.load()" />
      </div>
      <p v-else-if="outgoing.toSend.length === 0" class="pick-queue__muted" data-test="orders-send-empty">{{ t('staffOrders.toSendEmpty') }}</p>
      <ul v-else class="pick-queue__list">
        <li v-for="item in outgoing.toSend" :key="item.id" class="pick-queue__row pick-queue__row--send" data-test="orders-send-row">
          <div class="pick-queue__main">
            <span class="pick-queue__number" data-test="orders-send-line">{{ item.customer_first_name ? t('staffOrders.sendLine', { number: item.number, name: item.customer_first_name }) : t('picking.orderNumber', { number: item.number }) }}</span>
            <StatusPill v-if="item.status === 'delivery_failed'" tone="danger" icon="o_error" :label="t('staffOrders.failed')" data-test="orders-send-failed" />
            <span v-if="item.landmark" class="pick-queue__meta pick-queue__clip">{{ item.landmark }}</span>
            <span class="pick-queue__facts">
              <span v-if="item.bag_count" class="pick-queue__fact" :title="t('picking.slip.bags', { n: item.bag_count })" :aria-label="t('picking.slip.bags', { n: item.bag_count })" data-test="orders-send-bags"><q-icon name="o_shopping_bag" size="16px" /><span aria-hidden="true">{{ item.bag_count }}</span></span>
              <MoneyText :amount="item.total" size="md" />
              <span class="pick-queue__fact" :title="t(item.status === 'delivery_failed' ? 'staffOrders.failedAgo' : 'staffOrders.packedAgo', { time: age(item.since) })" data-test="orders-send-since"><q-icon name="o_schedule" size="16px" /><span>{{ age(item.since) }}</span></span>
            </span>
          </div>
          <router-link :to="slipPath(item.id)" class="pick-queue__action pick-queue__action--primary" :data-test="`orders-send-${item.id}`">
            <q-icon name="o_local_shipping" size="20px" /><span>{{ t('staffOrders.send') }}</span>
          </router-link>
        </li>
      </ul>
    </section>

    <section id="orders-on-the-way" class="pick-queue__section" data-test="orders-section-way">
      <h2 class="pick-queue__heading"><span>{{ t('staffOrders.onTheWay') }}</span><span class="pick-queue__count" data-test="orders-count-way">{{ outgoing.onTheWay.length }}</span></h2>
      <p v-if="outgoingLoading" class="pick-queue__muted" role="status" data-test="orders-way-loading">{{ t('picking.loading') }}</p>
      <div v-else-if="outgoingFailed" class="pick-queue__inline-error" role="alert" data-test="orders-way-error">
        <p><q-icon name="o_error" size="20px" /><span>{{ t('staffOrders.outgoingError') }}</span></p>
        <AppButton variant="secondary" :label="t('picking.retry')" data-test="orders-way-retry" @click="outgoing.load()" />
      </div>
      <p v-else-if="outgoing.onTheWay.length === 0" class="pick-queue__muted" data-test="orders-way-empty">{{ t('staffOrders.onTheWayEmpty') }}</p>
      <ul v-else class="pick-queue__list">
        <li v-for="item in outgoing.onTheWay" :key="item.id" class="pick-queue__row pick-queue__row--tap" data-test="orders-way-row" @click="openWay($event, item.id)">
          <div class="pick-queue__main">
            <span class="pick-queue__number" data-test="orders-way-line">{{ item.customer_first_name ? t('staffOrders.sendLine', { number: item.number, name: item.customer_first_name }) : t('picking.orderNumber', { number: item.number }) }}</span>
            <StatusPill v-if="!onTheWay(item)" tone="attention" icon="o_schedule" :label="t('adminOrders.delivery.status.assigned')" data-test="orders-way-status" />
            <span v-if="item.landmark" class="pick-queue__meta pick-queue__clip">{{ item.landmark }}</span>
            <StatusPill v-if="item.delivery?.provider === 'yandex'" tone="neutral" icon="o_local_shipping" :label="t('yandex.badge')" data-test="orders-way-yandex" />
            <span v-else-if="item.delivery" class="pick-queue__courier" data-test="orders-way-courier">
              <q-icon :name="item.delivery.provider === 'outside' ? 'o_local_taxi' : 'o_directions_bike'" size="18px" />
              <span>{{ item.delivery.courier_name ?? t('adminOrders.delivery.noName') }}</span>
            </span>
          </div>
          <a v-if="item.delivery?.provider === 'outside' && item.delivery.courier_phone" class="pick-queue__icon" :href="telLink(item.delivery.courier_phone)" :aria-label="t('staffOrders.callCourier')" :title="item.delivery.courier_phone" data-test="orders-way-phone">
            <q-icon name="o_call" size="22px" />
          </a>
          <router-link :to="slipPath(item.id)" class="pick-queue__icon pick-queue__icon--quiet" :aria-label="t('staffOrders.open')" :title="t('staffOrders.open')" :data-test="`orders-open-${item.id}`"><q-icon name="o_chevron_right" size="24px" /></router-link>
        </li>
      </ul>
    </section>
  </q-page>
</template>

<style scoped>
.pick-queue { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.pick-queue__title { font-size: var(--text-2xl); margin: 0; }
.pick-queue__chips { position: sticky; top: 0; z-index: 1; display: flex; gap: var(--space-2); overflow-x: auto; margin: 0 calc(-1 * var(--space-4)); padding: var(--space-2) var(--space-4); background: var(--ground); }
.pick-queue__chip { flex: 0 0 auto; display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); font: inherit; font-weight: 600; cursor: pointer; }
.pick-queue__chip:focus-visible, .pick-queue__action:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.pick-queue__count { display: inline-flex; align-items: center; justify-content: center; min-width: 24px; height: 24px; padding: 0 var(--space-2); border-radius: var(--radius-pill); background: var(--surface-2); color: var(--ink); font-size: var(--text-sm); font-weight: 700; }
.pick-queue__section { display: flex; flex-direction: column; gap: var(--space-2); scroll-margin-top: 72px; }
.pick-queue__section--urgent { padding: var(--space-3); border: 2px solid var(--attention); border-radius: var(--radius-md); background: var(--attention-tint); }
.pick-queue__section--urgent .pick-queue__heading { color: var(--attention); }
.pick-queue__heading { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-sm); font-weight: 700; line-height: 1.25; color: var(--ink-2); }
.pick-queue__muted { margin: 0; color: var(--ink-2); }
.pick-queue__error { margin: 0; color: var(--danger); }
.pick-queue__inline-error { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); color: var(--danger); }
.pick-queue__inline-error p { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.pick-queue__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.pick-queue__row { display: flex; align-items: center; gap: var(--space-3); min-height: 64px; padding: var(--space-2) var(--space-3); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); }
.pick-queue__main { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.pick-queue__number { font-size: var(--text-lg); font-weight: 700; }
.pick-queue__row--tap { cursor: pointer; padding-right: var(--space-1); gap: var(--space-1); }
.pick-queue__facts { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-1) var(--space-3); }
.pick-queue__fact { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--ink-2); font-size: var(--text-sm); font-weight: 600; }
.pick-queue__clip { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pick-queue__icon { flex: 0 0 auto; display: inline-flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); border-radius: var(--radius-pill); color: var(--primary); text-decoration: none; }
.pick-queue__icon--quiet { color: var(--ink-2); }
.pick-queue__icon:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.pick-queue__meta { color: var(--ink-2); font-size: var(--text-sm); }
.pick-queue__mine { font-weight: 700; color: var(--primary); }
.pick-queue__await { display: flex; align-items: center; gap: var(--space-1); font-size: var(--text-sm); font-weight: 700; color: var(--attention); }
.pick-queue__courier { display: inline-flex; align-items: center; gap: var(--space-1); font-weight: 600; }
.pick-queue__action { flex: 0 0 auto; display: inline-flex; align-items: center; justify-content: center; gap: var(--space-2); min-height: var(--touch); padding: 0 var(--space-4); border-radius: var(--radius-md); color: var(--primary); font-weight: 700; text-decoration: none; }
.pick-queue__action--primary { background: var(--primary); color: var(--ink-inverse); }
@media (min-width: 1024px) {
  .pick-queue__chips { display: none; }
}
</style>
