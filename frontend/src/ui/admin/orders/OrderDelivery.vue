<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { problemReasons, type ProblemReason } from '../../../core/api/courier'
import { telLink } from '../../../core/domain/adminOrders'
import { canAssign, cashDifference, collectsCash, deliveryCourierPhone, deliveryLook, deliveryWho, isActiveDelivery, parseCash, problemNoteMax, smsLink } from '../../../core/domain/courier'
import { formatOrderDate } from '../../../core/domain/orders'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'
import AppButton from '../../base/AppButton.vue'
import PhoneInput from '../../base/PhoneInput.vue'
import { phoneToSend } from '../../../core/domain/phone'
import AppCard from '../../base/AppCard.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'
import SelfDeliverButton from '../../staff/courier/SelfDeliverButton.vue'
import YandexAssign from './YandexAssign.vue'
import YandexDelivery from './YandexDelivery.vue'

const { t, locale } = useI18n()
const store = useAdminOrderStore()
const order = computed(() => store.order)
const delivery = computed(() => order.value?.delivery ?? null)
const assignable = computed(() => (order.value ? canAssign(order.value.status) : false))
const look = computed(() => (delivery.value ? deliveryLook(delivery.value.status) : null))
const active = computed(() => (delivery.value ? isActiveDelivery(delivery.value) : false))
const sheet = ref<'deliver' | 'problem' | null>(null)
const cashText = ref('')
const reason = ref<ProblemReason | ''>('')
const note = ref('')
const changing = ref(false)
const outsideName = ref('')
const outsidePhone = ref('')
const assigningId = ref<string | null>(null)
const copyState = ref<'idle' | 'copied' | 'failed'>('idle')
const who = computed(() => (delivery.value ? deliveryWho(delivery.value) : null))
const courierPhone = computed(() => (delivery.value ? deliveryCourierPhone(delivery.value) : null))
const linkUrl = computed(() => {
  const url = delivery.value?.link_url ?? null
  if (!url) return null
  return url.startsWith('/') && typeof window !== 'undefined' ? `${window.location.origin}${url}` : url
})
const shareText = computed(() => t('assignChoice.shareText', { number: order.value?.number ?? '', url: linkUrl.value ?? '' }))
const canShare = computed(() => typeof globalThis.navigator?.share === 'function')
const smsHref = computed(() => (delivery.value?.provider === 'outside' && delivery.value.courier_phone && linkUrl.value ? smsLink(delivery.value.courier_phone, shareText.value) : null))
const replaceable = computed(() => assignable.value && delivery.value?.status === 'assigned' && delivery.value.provider !== 'yandex')
const choicesOpen = computed(() => assignable.value && (!replaceable.value || changing.value))
const yandexShown = computed(() => !(delivery.value?.provider === 'yandex' && delivery.value.booking === 'api' && delivery.value.status === 'assigned'))
const outsideFields = computed(() => (store.actionErrorCode === 'delivery.outside_invalid' ? store.actionFields : null))

function openSheet(kind: 'deliver' | 'problem') {
  sheet.value = kind
  cashText.value = String(delivery.value?.amount_to_collect ?? '')
  reason.value = ''
  note.value = ''
}

async function pickedUp() {
  if (delivery.value) await store.pickedUpOnBehalf(delivery.value.id)
}

async function confirmDelivered() {
  if (delivery.value && (await store.deliveredOnBehalf(delivery.value, cashText.value))) sheet.value = null
}

async function confirmProblem() {
  if (delivery.value && reason.value && (await store.problemOnBehalf(delivery.value.id, reason.value, note.value))) sheet.value = null
}

async function assign(courierId: string) {
  assigningId.value = courierId
  const ok = await store.assign(courierId)
  assigningId.value = null
  if (ok) changing.value = false
}

async function assignOutside() {
  if (!(await store.assignOutside(outsideName.value, phoneToSend(outsidePhone.value)))) return
  outsideName.value = ''
  outsidePhone.value = ''
  changing.value = false
}

async function copyLink() {
  if (!linkUrl.value) return
  try {
    await globalThis.navigator.clipboard.writeText(linkUrl.value)
    copyState.value = 'copied'
  } catch {
    copyState.value = 'failed'
  }
}

async function shareLink() {
  if (!linkUrl.value) return
  try {
    await globalThis.navigator.share({ text: shareText.value, url: linkUrl.value })
  } catch {
    return
  }
}

watch(linkUrl, () => {
  copyState.value = 'idle'
})
watch(assignable, (value) => {
  if (value) void store.loadCouriers()
}, { immediate: true })
</script>

<template>
  <AppCard v-if="delivery || assignable" :title="t('adminOrders.delivery.title')" data-test="order-delivery">
    <YandexDelivery v-if="delivery && delivery.provider === 'yandex'" :delivery="delivery" />
    <div v-else-if="delivery" class="order-delivery__card" data-test="delivery-card">
      <StatusPill v-if="look" :tone="look.tone" :icon="look.icon" :label="t(`adminOrders.delivery.status.${delivery.status}`)" data-test="delivery-status" />
      <StatusPill v-if="delivery.auto" tone="info" icon="o_bolt" :label="t('dispatch.auto')" data-test="delivery-auto" />
      <p class="order-delivery__strong" data-test="delivery-courier">{{ who ?? t('adminOrders.delivery.noName') }}</p>
      <StatusPill v-if="delivery.provider === 'outside'" tone="neutral" icon="o_local_taxi" :label="t('assignChoice.outsidePill')" data-test="delivery-outside" />
      <a v-if="courierPhone" class="order-delivery__link" :href="telLink(courierPhone)" data-test="delivery-courier-phone">
        <q-icon name="o_call" size="20px" />
        <span>{{ t('assignChoice.callCourier', { phone: courierPhone }) }}</span>
      </a>
      <p v-if="delivery.assigned_at" class="order-delivery__muted">{{ t('adminOrders.delivery.assignedAt', { time: formatOrderDate(delivery.assigned_at, locale) }) }}</p>
      <p v-if="delivery.picked_up_at" class="order-delivery__muted" data-test="delivery-picked-at">{{ t('adminOrders.delivery.pickedUpAt', { time: formatOrderDate(delivery.picked_up_at, locale) }) }}</p>
      <p v-if="delivery.delivered_at" class="order-delivery__muted" data-test="delivery-delivered-at">{{ t('adminOrders.delivery.deliveredAt', { time: formatOrderDate(delivery.delivered_at, locale) }) }}</p>
      <p v-if="delivery.failed_at" class="order-delivery__muted">{{ t('adminOrders.delivery.failedAt', { time: formatOrderDate(delivery.failed_at, locale) }) }}</p>
      <dl v-if="collectsCash(delivery) || delivery.cash_collected !== null" class="order-delivery__totals">
        <dt>{{ t('adminOrders.delivery.expected') }}</dt><dd><MoneyText :amount="delivery.cash_expected ?? delivery.amount_to_collect" data-test="delivery-expected" /></dd>
        <template v-if="delivery.cash_collected !== null">
          <dt>{{ t('adminOrders.delivery.collected') }}</dt><dd><MoneyText :amount="delivery.cash_collected" data-test="delivery-collected" /></dd>
          <template v-if="cashDifference(delivery) !== 0">
            <dt class="order-delivery__danger">{{ t('adminOrders.delivery.difference') }}</dt><dd><MoneyText :amount="cashDifference(delivery)" data-test="delivery-difference" /></dd>
          </template>
        </template>
      </dl>
      <p v-if="delivery.problem" class="order-delivery__danger" data-test="delivery-problem">
        <q-icon name="o_report" size="20px" />
        <span>{{ t('adminOrders.delivery.problem', { reason: t(`adminOrders.delivery.reasons.${delivery.problem.reason}`) }) }}</span>
      </p>
      <p v-if="delivery.problem?.note" class="order-delivery__muted" data-test="delivery-problem-note">{{ t('adminOrders.delivery.note', { note: delivery.problem.note }) }}</p>
      <p v-if="delivery.status === 'cancelled'" class="order-delivery__cancelled" role="status" data-test="delivery-cancelled">
        <q-icon name="o_block" size="20px" />
        <span>{{ t('adminOrders.delivery.cancelledNote') }}</span>
      </p>
      <div v-if="linkUrl && active" class="order-delivery__linkbox" data-test="delivery-link">
        <h3 class="order-delivery__h3">{{ t('assignChoice.linkTitle') }}</h3>
        <p class="order-delivery__muted">{{ t('assignChoice.linkHint') }}</p>
        <p class="order-delivery__url" data-test="delivery-link-url">{{ linkUrl }}</p>
        <div class="order-delivery__buttons">
          <AppButton type="button" variant="secondary" icon="o_content_copy" :label="t('assignChoice.copy')" data-test="delivery-link-copy" @click="copyLink()" />
          <AppButton v-if="canShare" type="button" variant="secondary" icon="o_share" :label="t('assignChoice.share')" data-test="delivery-link-share" @click="shareLink()" />
          <a v-if="smsHref" class="order-delivery__link order-delivery__link--button" :href="smsHref" data-test="delivery-link-sms">
            <q-icon name="o_sms" size="20px" />
            <span>{{ t('assignChoice.sms') }}</span>
          </a>
        </div>
        <p v-if="copyState === 'copied'" class="order-delivery__ok" role="status" data-test="delivery-link-copied"><q-icon name="o_check_circle" size="20px" /><span>{{ t('assignChoice.copied') }}</span></p>
        <p v-else-if="copyState === 'failed'" class="order-delivery__danger" role="alert" data-test="delivery-link-copy-failed"><q-icon name="o_error" size="20px" /><span>{{ t('assignChoice.copyFailed') }}</span></p>
      </div>
      <div v-if="active" class="order-delivery__behalf" data-test="delivery-behalf">
        <h3 class="order-delivery__h3">{{ t('adminOrders.delivery.onBehalf') }}</h3>
        <div v-if="sheet === 'deliver'" class="order-delivery__card" data-test="behalf-deliver-sheet">
          <label v-if="collectsCash(delivery)" class="order-delivery__field">
            <span>{{ t('adminOrders.delivery.cashLabel') }}</span>
            <input v-model="cashText" type="text" inputmode="numeric" autocomplete="off" data-test="behalf-cash" @keydown.enter.prevent="confirmDelivered()">
            <small v-if="parseCash(cashText) === null" class="order-delivery__danger" data-test="behalf-cash-invalid">{{ t('adminOrders.delivery.cashInvalid') }}</small>
          </label>
          <div class="order-delivery__buttons">
            <AppButton variant="quiet" type="button" :label="t('adminOrders.delivery.cancel')" :disabled="store.pending" data-panel-dismiss @click="sheet = null" />
            <AppButton type="button" :label="t('adminOrders.delivery.confirmDelivered')" :disabled="store.pending || (collectsCash(delivery) && parseCash(cashText) === null)" :loading="store.pendingAction === 'delivered'" data-test="behalf-deliver-confirm" @click="confirmDelivered()" />
          </div>
        </div>
        <div v-else-if="sheet === 'problem'" class="order-delivery__card" data-test="behalf-problem-sheet">
          <fieldset class="order-delivery__reasons">
            <legend>{{ t('adminOrders.delivery.reasonLabel') }}</legend>
            <label v-for="item in problemReasons" :key="item" class="order-delivery__reason">
              <input v-model="reason" type="radio" name="behalf-reason" :value="item" :data-test="`behalf-reason-${item}`">
              <span>{{ t(`adminOrders.delivery.reasons.${item}`) }}</span>
            </label>
          </fieldset>
          <label class="order-delivery__field">
            <span>{{ t('adminOrders.delivery.noteLabel') }}</span>
            <textarea v-model="note" rows="2" :maxlength="problemNoteMax" data-test="behalf-note" />
          </label>
          <div class="order-delivery__buttons">
            <AppButton variant="quiet" type="button" :label="t('adminOrders.delivery.cancel')" :disabled="store.pending" data-panel-dismiss @click="sheet = null" />
            <AppButton type="button" variant="danger" :label="t('adminOrders.delivery.send')" :disabled="store.pending || !reason" :loading="store.pendingAction === 'problem'" data-test="behalf-problem-confirm" @click="confirmProblem()" />
          </div>
        </div>
        <div v-else class="order-delivery__buttons">
          <AppButton v-if="delivery.status === 'assigned'" type="button" :label="t('adminOrders.delivery.pickedUp')" :disabled="store.pending" :loading="store.pendingAction === 'picked_up'" data-test="behalf-picked-up" @click="pickedUp()" />
          <AppButton v-else type="button" :label="t('adminOrders.delivery.delivered')" :disabled="store.pending" data-test="behalf-delivered" @click="openSheet('deliver')" />
          <AppButton type="button" variant="danger" :label="t('adminOrders.delivery.problemAction')" :disabled="store.pending" data-test="behalf-problem" @click="openSheet('problem')" />
        </div>
      </div>
    </div>

    <AppButton v-if="replaceable && !changing" class="order-delivery__change" type="button" variant="secondary" icon="o_swap_horiz" :label="t('assignChoice.change')" :disabled="store.pending" data-test="change-courier" @click="changing = true" />
    <div v-if="choicesOpen" class="order-delivery__assign" data-test="assign-panel">
      <h3 class="order-delivery__h3">{{ delivery && delivery.status === 'assigned' ? t('adminOrders.delivery.reassignTitle') : t('adminOrders.delivery.assignTitle') }}</h3>
      <section class="order-delivery__choice" data-test="choice-store">
        <h4 class="order-delivery__h4"><q-icon name="o_directions_bike" size="20px" /><span>{{ t('assignChoice.store') }}</span></h4>
        <p v-if="store.couriersState === 'loading' || store.couriersState === 'idle'" class="order-delivery__muted" data-test="couriers-loading">{{ t('adminOrders.delivery.couriersLoading') }}</p>
        <p v-else-if="store.couriersState === 'error'" class="order-delivery__danger" role="alert" data-test="couriers-error">
          <q-icon name="o_error" size="20px" />
          <span>{{ t('adminOrders.delivery.couriersError') }}</span>
          <AppButton variant="secondary" :label="t('adminOrders.retry')" @click="store.loadCouriers()" />
        </p>
        <p v-else-if="store.couriers.length === 0" class="order-delivery__muted" data-test="couriers-empty">{{ t('adminOrders.delivery.noCouriers') }}</p>
        <ul v-else class="order-delivery__couriers">
          <li v-for="courier in store.couriers" :key="courier.id">
            <button type="button" class="order-delivery__courier" :disabled="store.pending" :aria-busy="assigningId === courier.id ? 'true' : undefined" :data-test="`assign-courier-${courier.id}`" @click="assign(courier.id)">
              <span class="order-delivery__courier-name">{{ courier.name ?? t('adminOrders.delivery.noName') }}</span>
              <span class="order-delivery__courier-meta">
                <StatusPill v-if="typeof courier.on_shift === 'boolean'" :tone="courier.on_shift ? 'done' : 'neutral'" :icon="courier.on_shift ? 'o_circle' : 'o_bedtime'" :label="courier.on_shift ? t('dispatch.courierOnShift') : t('dispatch.courierOffShift')" data-test="assign-shift" />
                <span data-test="assign-active">{{ t('assignChoice.activeCount', { n: courier.active_deliveries }) }}</span>
                <q-icon :name="courier.telegram_linked ? 'o_send' : 'o_phonelink_off'" size="20px" :aria-label="courier.telegram_linked ? t('adminOrders.delivery.telegram') : t('adminOrders.delivery.noTelegram')" />
              </span>
            </button>
          </li>
        </ul>
        <SelfDeliverButton v-if="order" :order-id="order.id" :disabled="store.pending" />
      </section>
      <section class="order-delivery__choice" data-test="choice-outside">
        <h4 class="order-delivery__h4"><q-icon name="o_local_taxi" size="20px" /><span>{{ t('assignChoice.outside') }}</span></h4>
        <label class="order-delivery__field">
          <span>{{ t('assignChoice.nameLabel') }}</span>
          <input v-model="outsideName" type="text" autocomplete="off" maxlength="60" :placeholder="t('assignChoice.namePlaceholder')" :aria-invalid="outsideFields?.name ? true : undefined" data-test="outside-name" @keydown.enter.prevent="assignOutside()">
          <small v-if="outsideFields?.name" class="order-delivery__danger" data-test="outside-name-error">{{ t('assignChoice.nameError') }}</small>
        </label>
        <label class="order-delivery__field">
          <span>{{ t('assignChoice.phoneLabel') }}</span>
          <PhoneInput v-model="outsidePhone" autocomplete="off" :invalid="Boolean(outsideFields?.phone)" data-test="outside-phone" @keydown.enter.prevent="assignOutside()" />
          <small v-if="outsideFields?.phone" class="order-delivery__danger" data-test="outside-phone-error">{{ t('assignChoice.phoneError') }}</small>
        </label>
        <AppButton type="button" size="lg" block icon="o_local_taxi" :label="t('assignChoice.give')" :disabled="store.pending" :loading="store.pendingAction === 'assign_outside'" data-test="outside-assign" @click="assignOutside()" />
      </section>
      <details v-if="yandexShown" class="order-delivery__choice order-delivery__yandex" data-test="choice-yandex">
        <summary class="order-delivery__summary"><q-icon name="o_local_shipping" size="20px" /><span>{{ t('assignChoice.yandex') }}</span></summary>
        <YandexAssign :update="delivery?.provider === 'yandex' && delivery.status === 'assigned'" />
      </details>
      <AppButton v-if="replaceable" type="button" variant="quiet" :label="t('assignChoice.closeChange')" :disabled="store.pending" data-test="change-courier-close" @click="changing = false" />
    </div>
  </AppCard>
</template>

<style scoped>
.order-delivery__card, .order-delivery__assign { display: flex; flex-direction: column; gap: var(--space-2); }
.order-delivery__assign { margin-top: var(--space-3); }
.order-delivery__h3 { font-size: var(--text-md); margin: 0; }
.order-delivery__strong { font-weight: 700; margin: 0; }
.order-delivery__muted, .order-delivery__danger { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.order-delivery__muted { color: var(--ink-2); font-size: var(--text-sm); }
.order-delivery__danger { color: var(--danger); }
.order-delivery__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.order-delivery__field select { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
.order-delivery__totals { display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); margin: 0; }
.order-delivery__totals dd { margin: 0; text-align: right; }
.order-delivery__cancelled { display: flex; align-items: center; gap: var(--space-2); margin: 0; padding: var(--space-2) var(--space-3); border-radius: var(--radius-md); background: var(--surface-2); color: var(--ink); font-weight: 600; }
.order-delivery__behalf { display: flex; flex-direction: column; gap: var(--space-2); margin-top: var(--space-2); }
.order-delivery__buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.order-delivery__reasons { display: flex; flex-direction: column; gap: var(--space-1); border: 0; margin: 0; padding: 0; }
.order-delivery__reason { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); }
.order-delivery__field input, .order-delivery__field textarea { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
.order-delivery__h4 { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-md); font-weight: 700; line-height: 1.25; margin: 0; }
.order-delivery__choice { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.order-delivery__couriers { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.order-delivery__courier { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-1); width: 100%; min-height: 56px; padding: var(--space-2) var(--space-3); border: 1px solid var(--primary); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
.order-delivery__courier:disabled { opacity: 0.6; cursor: default; }
.order-delivery__courier-name { font-size: var(--text-lg); font-weight: 700; }
.order-delivery__courier-meta { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); color: var(--ink-2); font-size: var(--text-sm); }
.order-delivery__summary { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); font-weight: 700; cursor: pointer; }
.order-delivery__link { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); color: var(--primary); font-weight: 600; text-decoration: none; }
.order-delivery__link--button { padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); }
.order-delivery__linkbox { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border-radius: var(--radius-lg); background: var(--surface-2); }
.order-delivery__url { margin: 0; font-size: var(--text-sm); overflow-wrap: anywhere; user-select: all; }
.order-delivery__ok { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--primary); font-weight: 600; }
.order-delivery__change { margin-top: var(--space-3); }
</style>
