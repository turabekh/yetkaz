<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute } from 'vue-router'
import { problemReasons, type ProblemReason } from '../../core/api/courier'
import { telLink } from '../../core/domain/adminOrders'
import { collectsCash, deliveryLook, deliveryMapLink, parseCash, problemNoteMax } from '../../core/domain/courier'
import { translateErrorCode } from '../../core/i18n/errors'
import { useDeliveryLinkStore } from '../../core/stores/deliveryLink'
import AppButton from '../base/AppButton.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import MoneyText from '../base/MoneyText.vue'
import StatusPill from '../base/StatusPill.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'

useSurfaceLocale('staff')
const { t } = useI18n()
const route = useRoute()
const store = useDeliveryLinkStore()
const token = computed(() => String(route.params.token ?? ''))
const delivery = computed(() => store.delivery)
const sheet = ref<'deliver' | 'problem' | null>(null)
const cashText = ref('')
const reason = ref<ProblemReason | ''>('')
const note = ref('')
const busy = computed(() => store.pendingAction !== null)
const mapHref = computed(() => (delivery.value?.address ? deliveryMapLink(delivery.value.address) : null))
const canPickUp = computed(() => delivery.value?.status === 'assigned' && delivery.value.provider === 'own')
const finished = computed(() => delivery.value?.status === 'delivered' || delivery.value?.status === 'failed')

function openDeliver() {
  sheet.value = 'deliver'
  cashText.value = String(delivery.value?.amount_to_collect ?? '')
}
function openProblem() {
  sheet.value = 'problem'
  reason.value = ''
  note.value = ''
}
async function confirmDeliver() {
  if (await store.delivered(cashText.value)) sheet.value = null
}
async function confirmProblem() {
  if (reason.value && (await store.problem(reason.value, note.value))) sheet.value = null
}

watch(token, (value) => {
  sheet.value = null
  if (value) void store.load(value)
}, { immediate: true })
</script>

<template>
  <div class="dlink">
    <header class="dlink__bar">
      <strong class="dlink__brand" data-test="link-store">{{ delivery?.store_name ?? t('deliveryLink.title') }}</strong>
      <LocaleSwitch />
    </header>
    <main class="dlink__main">
      <p v-if="store.state === 'loading' || store.state === 'idle'" class="dlink__muted" role="status" data-test="link-loading">{{ t('deliveryLink.loading') }}</p>
      <section v-else-if="store.state === 'invalid'" class="dlink__notice" role="alert" data-test="link-invalid">
        <q-icon name="o_link_off" size="48px" />
        <h1 class="dlink__title">{{ t('deliveryLink.invalidTitle') }}</h1>
        <p class="dlink__muted">{{ t('deliveryLink.invalidHint') }}</p>
        <a v-if="delivery?.store_phone" class="dlink__call" :href="telLink(delivery.store_phone)" data-test="link-store-phone">
          <q-icon name="o_call" size="24px" />
          <span>{{ t('deliveryLink.callStore', { phone: delivery.store_phone }) }}</span>
        </a>
      </section>
      <section v-else-if="!delivery" class="dlink__notice" role="alert" data-test="link-error">
        <q-icon name="o_error" size="48px" />
        <p>{{ store.errorCode === 'delivery.link_throttled' ? translateErrorCode(t, store.errorCode) : t('deliveryLink.loadError') }}</p>
        <AppButton size="lg" block :label="t('deliveryLink.retry')" data-test="link-retry" @click="store.load(token)" />
      </section>
      <template v-else>
        <article class="dlink__card" data-test="link-card">
          <header class="dlink__head">
            <h1 class="dlink__title" data-test="link-number">{{ t('deliveryLink.orderNumber', { number: delivery.order_number }) }}</h1>
            <StatusPill :tone="deliveryLook(delivery.status).tone" :icon="deliveryLook(delivery.status).icon" :label="t(`deliveryLink.status.${delivery.status}`)" data-test="link-status" />
          </header>
          <p class="dlink__name" data-test="link-name">{{ delivery.customer_first_name ?? t('deliveryLink.customerUnknown') }}</p>
          <a v-if="delivery.customer_phone" class="dlink__call" :href="telLink(delivery.customer_phone)" data-test="link-phone">
            <q-icon name="o_call" size="24px" />
            <span class="dlink__call-text"><span>{{ t('deliveryLink.callCustomer') }}</span><small>{{ delivery.customer_phone }}</small></span>
          </a>
          <template v-if="delivery.address">
            <p v-if="delivery.address.landmark" class="dlink__line dlink__line--strong" data-test="link-landmark">{{ t('deliveryLink.landmark', { landmark: delivery.address.landmark }) }}</p>
            <p v-if="delivery.address.street || delivery.address.house" class="dlink__line" data-test="link-street">{{ t('deliveryLink.addressLine', { street: delivery.address.street ?? '', house: delivery.address.house ?? '' }) }}</p>
            <a v-if="mapHref" class="dlink__map" :href="mapHref" target="_blank" rel="noopener" data-test="link-map">
              <q-icon name="o_map" size="24px" />
              <span>{{ t('deliveryLink.openMap') }}</span>
            </a>
          </template>
          <p v-if="delivery.bag_count" class="dlink__line" data-test="link-bags">{{ t('deliveryLink.bags', { n: delivery.bag_count }) }}</p>
          <div class="dlink__amount" data-test="link-amount">
            <template v-if="collectsCash(delivery)">
              <span>{{ t('deliveryLink.collect') }}</span>
              <MoneyText :amount="delivery.amount_to_collect" size="3xl" />
            </template>
            <span v-else class="dlink__paid" data-test="link-paid"><q-icon name="o_check_circle" size="28px" />{{ t('deliveryLink.paid') }}</span>
          </div>
        </article>

        <section v-if="delivery.status === 'delivered'" class="dlink__notice dlink__notice--done" role="status" data-test="link-done">
          <q-icon name="o_check_circle" size="48px" />
          <h2 class="dlink__title">{{ t('deliveryLink.doneTitle') }}</h2>
        </section>
        <section v-else-if="delivery.status === 'failed'" class="dlink__notice" role="status" data-test="link-failed">
          <q-icon name="o_report" size="48px" />
          <h2 class="dlink__title">{{ t('deliveryLink.failedTitle') }}</h2>
          <p class="dlink__muted">{{ t('deliveryLink.failedHint') }}</p>
        </section>
        <a v-if="finished && delivery.store_phone" class="dlink__call" :href="telLink(delivery.store_phone)" data-test="link-store-phone">
          <q-icon name="o_call" size="24px" />
          <span>{{ t('deliveryLink.callStore', { phone: delivery.store_phone }) }}</span>
        </a>

        <p v-if="store.actionErrorCode" class="dlink__error" role="alert" data-test="link-action-error">
          <q-icon name="o_error" size="20px" />
          <span>{{ translateErrorCode(t, store.actionErrorCode) }}</span>
        </p>

        <div v-if="!finished" class="dlink__actions">
          <div v-if="sheet === 'deliver'" class="dlink__sheet" data-test="link-deliver-sheet">
            <label v-if="collectsCash(delivery)" class="dlink__field">
              <span>{{ t('deliveryLink.cashLabel') }}</span>
              <input v-model="cashText" type="text" inputmode="numeric" autocomplete="off" data-test="link-cash" @keydown.enter.prevent="confirmDeliver()">
              <small v-if="parseCash(cashText) === null" class="dlink__error" data-test="link-cash-invalid">{{ t('deliveryLink.cashInvalid') }}</small>
            </label>
            <AppButton type="button" size="lg" block :label="t('deliveryLink.confirm')" :disabled="busy || (collectsCash(delivery) && parseCash(cashText) === null)" :loading="store.pendingAction === 'delivered'" data-test="link-deliver-confirm" @click="confirmDeliver()" />
            <AppButton type="button" variant="quiet" size="lg" block :label="t('deliveryLink.cancel')" :disabled="busy" @click="sheet = null" />
          </div>
          <div v-else-if="sheet === 'problem'" class="dlink__sheet" data-test="link-problem-sheet">
            <fieldset class="dlink__reasons">
              <legend>{{ t('deliveryLink.problemTitle') }}</legend>
              <label v-for="item in problemReasons" :key="item" class="dlink__reason">
                <input v-model="reason" type="radio" name="link-reason" :value="item" :data-test="`link-reason-${item}`">
                <span>{{ t(`deliveryLink.reasons.${item}`) }}</span>
              </label>
            </fieldset>
            <label class="dlink__field">
              <span>{{ t('deliveryLink.note') }}</span>
              <textarea v-model="note" rows="2" :maxlength="problemNoteMax" data-test="link-note" />
            </label>
            <AppButton type="button" variant="danger" size="lg" block :label="t('deliveryLink.send')" :disabled="busy || !reason" :loading="store.pendingAction === 'problem'" data-test="link-problem-confirm" @click="confirmProblem()" />
            <AppButton type="button" variant="quiet" size="lg" block :label="t('deliveryLink.cancel')" :disabled="busy" @click="sheet = null" />
          </div>
          <template v-else>
            <AppButton v-if="canPickUp" type="button" size="lg" block icon="o_shopping_bag" :label="t('deliveryLink.pickedUp')" :disabled="busy" :loading="store.pendingAction === 'picked_up'" data-test="link-picked-up" @click="store.pickedUp()" />
            <template v-if="delivery.can_act">
              <AppButton type="button" size="lg" block icon="o_check_circle" :label="t('deliveryLink.delivered')" :disabled="busy" data-test="link-delivered" @click="openDeliver()" />
              <AppButton type="button" variant="secondary" size="lg" block icon="o_report" :label="t('deliveryLink.problem')" :disabled="busy" data-test="link-problem" @click="openProblem()" />
            </template>
            <p v-else-if="!canPickUp" class="dlink__muted" data-test="link-waiting">{{ t('deliveryLink.waiting') }}</p>
          </template>
        </div>
      </template>
    </main>
  </div>
</template>

<style scoped>
.dlink { min-height: 100vh; background: var(--surface-2); color: var(--ink); }
.dlink__bar { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); min-height: 56px; padding: var(--space-2) var(--space-4); background: var(--primary); color: var(--ink-inverse); }
.dlink__brand { font-size: var(--text-lg); overflow-wrap: anywhere; }
.dlink__main { display: flex; flex-direction: column; gap: var(--space-3); max-width: 520px; margin: 0 auto; padding: var(--space-4); }
.dlink__card, .dlink__sheet, .dlink__notice { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
.dlink__notice { align-items: center; text-align: center; color: var(--ink); }
.dlink__notice--done { color: var(--primary); }
.dlink__head { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--space-2); }
.dlink__title { font-size: var(--text-xl); margin: 0; }
.dlink__name { font-size: var(--text-lg); font-weight: 700; margin: 0; }
.dlink__line { margin: 0; font-size: var(--text-md); }
.dlink__line--strong { font-weight: 600; }
.dlink__call, .dlink__map { display: flex; align-items: center; justify-content: center; gap: var(--space-2); min-height: 56px; padding: var(--space-2) var(--space-4); border-radius: var(--radius-md); font-size: var(--text-lg); font-weight: 700; text-decoration: none; }
.dlink__call { background: var(--primary); color: var(--ink-inverse); }
.dlink__call-text { display: flex; flex-direction: column; align-items: flex-start; line-height: 1.25; }
.dlink__call-text small { font-size: var(--text-sm); font-weight: 400; }
.dlink__map { border: 1px solid var(--primary); color: var(--primary); background: var(--surface); }
.dlink__amount { display: flex; flex-direction: column; gap: var(--space-1); padding-top: var(--space-3); border-top: 1px solid var(--line); font-weight: 600; }
.dlink__paid { display: inline-flex; align-items: center; gap: var(--space-2); color: var(--primary); font-size: var(--text-2xl); font-weight: 700; }
.dlink__actions { display: flex; flex-direction: column; gap: var(--space-3); }
.dlink__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; }
.dlink__field input, .dlink__field textarea { min-height: 56px; padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-xl); }
.dlink__reasons { display: flex; flex-direction: column; gap: var(--space-1); border: 0; margin: 0; padding: 0; }
.dlink__reasons legend { font-weight: 600; margin-bottom: var(--space-2); }
.dlink__reason { display: flex; align-items: center; gap: var(--space-3); min-height: 56px; font-size: var(--text-lg); }
.dlink__reason input { width: 24px; height: 24px; }
.dlink__muted { margin: 0; color: var(--ink-2); }
.dlink__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); }
</style>
