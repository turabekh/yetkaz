<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { telLink } from '../../../core/domain/adminOrders'
import { deliveryLook, smsLink } from '../../../core/domain/courier'
import { deliveryStatuses, type DeliveryStatus } from '../../../core/api/courier'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useCourierStore } from '../../../core/stores/courier'
import { assignDisabledCode, outsidePending, useOrderSendStore } from '../../../core/stores/orderSend'
import AppButton from '../../base/AppButton.vue'
import PhoneInput from '../../base/PhoneInput.vue'
import { phoneToSend } from '../../../core/domain/phone'
import StatusPill from '../../base/StatusPill.vue'
import SelfDeliverButton from '../courier/SelfDeliverButton.vue'

const props = defineProps<{ orderId: string; orderNumber: number; slipStatus: string }>()
const { t } = useI18n()
const router = useRouter()
const store = useOrderSendStore()
const courier = useCourierStore()
const outsideName = ref('')
const outsidePhone = ref('')
const copyState = ref<'idle' | 'copied' | 'failed'>('idle')

const mine = computed(() => store.orderId === props.orderId)
const delivery = computed(() => (mine.value ? store.delivery : null))
const status = computed(() => (mine.value && store.orderStatus ? store.orderStatus : props.slipStatus))
const active = computed(() => delivery.value?.status === 'assigned' || delivery.value?.status === 'picked_up')
const choosing = computed(() => (status.value === 'packed' || status.value === 'delivery_failed') && !active.value)
const summary = computed(() => (choosing.value ? null : delivery.value))
const loading = computed(() => store.state === 'loading' && !delivery.value)
const busy = computed(() => store.pending !== null || courier.takePendingId !== null)
const knownStatus = computed(() => {
  const value = summary.value?.status
  return value && (deliveryStatuses as readonly string[]).includes(value) ? (value as DeliveryStatus) : null
})
const look = computed(() => (knownStatus.value ? deliveryLook(knownStatus.value) : null))
const linkUrl = computed(() => {
  const url = summary.value?.link_url ?? null
  if (!url) return null
  return url.startsWith('/') && typeof window !== 'undefined' ? `${window.location.origin}${url}` : url
})
const shareText = computed(() => t('assignChoice.shareText', { number: props.orderNumber, url: linkUrl.value ?? '' }))
const canShare = computed(() => typeof globalThis.navigator?.share === 'function')
const smsHref = computed(() => (summary.value?.provider === 'outside' && summary.value.courier_phone && linkUrl.value ? smsLink(summary.value.courier_phone, shareText.value) : null))
const actionError = computed(() => (store.actionError && store.actionError !== assignDisabledCode ? translateErrorCode(t, store.actionError) : ''))

async function sendOutside() {
  if (!(await store.sendOutside(outsideName.value, phoneToSend(outsidePhone.value)))) return
  outsideName.value = ''
  outsidePhone.value = ''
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

function next() {
  void router.push('/staff/picking')
}

watch(linkUrl, () => {
  copyState.value = 'idle'
})
watch(() => props.orderId, (id) => {
  outsideName.value = ''
  outsidePhone.value = ''
  void store.load(id)
  void store.loadCouriers()
}, { immediate: true })
</script>

<template>
  <section v-if="loading || choosing || summary || store.state === 'error'" class="send" data-test="send-panel">
    <h2 class="send__title"><q-icon name="o_local_shipping" size="24px" /><span>{{ t('picking.send.title') }}</span></h2>

    <p v-if="loading" class="send__muted" role="status" data-test="send-loading"><q-spinner size="20px" /><span>{{ t('picking.send.loading') }}</span></p>
    <p v-if="store.state === 'error' && mine" class="send__danger" role="alert" data-test="send-load-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('picking.send.loadError') }}</span>
      <AppButton variant="secondary" type="button" :label="t('picking.retry')" data-test="send-retry" @click="store.load(orderId)" />
    </p>

    <div v-if="summary" class="send__summary" data-test="send-summary">
      <StatusPill v-if="look" :tone="look.tone" :icon="look.icon" :label="t(`adminOrders.delivery.status.${summary.status}`)" data-test="send-status" />
      <p class="send__who" data-test="send-who">{{ summary.courier_name ?? t('adminOrders.delivery.noName') }}</p>
      <StatusPill v-if="summary.provider === 'outside'" tone="neutral" icon="o_local_taxi" :label="t('assignChoice.outsidePill')" data-test="send-outside-pill" />
      <a v-if="summary.courier_phone" class="send__link" :href="telLink(summary.courier_phone)" data-test="send-phone">
        <q-icon name="o_call" size="20px" />
        <span>{{ t('assignChoice.callCourier', { phone: summary.courier_phone }) }}</span>
      </a>
      <div v-if="linkUrl && active" class="send__linkbox" data-test="send-link">
        <h3 class="send__h3">{{ t('assignChoice.linkTitle') }}</h3>
        <p class="send__muted">{{ t('assignChoice.linkHint') }}</p>
        <p class="send__url" data-test="send-link-url">{{ linkUrl }}</p>
        <div class="send__buttons">
          <AppButton type="button" variant="secondary" icon="o_content_copy" :label="t('assignChoice.copy')" data-test="send-link-copy" @click="copyLink()" />
          <AppButton v-if="canShare" type="button" variant="secondary" icon="o_share" :label="t('assignChoice.share')" data-test="send-link-share" @click="shareLink()" />
          <a v-if="smsHref" class="send__link send__link--button" :href="smsHref" data-test="send-link-sms">
            <q-icon name="o_sms" size="20px" />
            <span>{{ t('assignChoice.sms') }}</span>
          </a>
        </div>
        <p v-if="copyState === 'copied'" class="send__ok" role="status" data-test="send-link-copied"><q-icon name="o_check_circle" size="20px" /><span>{{ t('assignChoice.copied') }}</span></p>
        <p v-else-if="copyState === 'failed'" class="send__danger" role="alert" data-test="send-link-copy-failed"><q-icon name="o_error" size="20px" /><span>{{ t('assignChoice.copyFailed') }}</span></p>
      </div>
      <AppButton type="button" size="lg" block icon="o_arrow_forward" :label="t('picking.send.next')" data-test="send-next" @click="next()" />
    </div>

    <template v-else-if="choosing">
      <section class="send__choice" data-test="send-store">
        <h3 class="send__h3"><q-icon name="o_directions_bike" size="20px" /><span>{{ t('assignChoice.store') }}</span></h3>
        <p v-if="store.assignDisabled" class="send__muted" data-test="send-assign-disabled">{{ translateErrorCode(t, assignDisabledCode) }}</p>
        <template v-else>
          <p v-if="store.couriersState === 'loading' || store.couriersState === 'idle'" class="send__muted" role="status" data-test="send-couriers-loading">{{ t('adminOrders.delivery.couriersLoading') }}</p>
          <p v-else-if="store.couriersState === 'error'" class="send__danger" role="alert" data-test="send-couriers-error">
            <q-icon name="o_error" size="20px" />
            <span>{{ t('adminOrders.delivery.couriersError') }}</span>
            <AppButton variant="secondary" type="button" :label="t('picking.retry')" @click="store.loadCouriers()" />
          </p>
          <p v-else-if="store.couriers.length === 0" class="send__muted" data-test="send-couriers-empty">{{ t('adminOrders.delivery.noCouriers') }}</p>
          <ul v-else class="send__couriers">
            <li v-for="item in store.couriers" :key="item.id">
              <button type="button" class="send__courier" :disabled="busy" :aria-busy="store.pending === item.id ? 'true' : undefined" :data-test="`send-courier-${item.id}`" @click="store.sendCourier(item.id)">
                <span class="send__courier-name">
                  <span>{{ item.name ?? t('adminOrders.delivery.noName') }}</span>
                  <q-spinner v-if="store.pending === item.id" size="20px" data-test="send-courier-spinner" />
                </span>
                <span class="send__courier-meta">
                  <StatusPill v-if="typeof item.on_shift === 'boolean'" :tone="item.on_shift ? 'done' : 'neutral'" :icon="item.on_shift ? 'o_circle' : 'o_bedtime'" :label="item.on_shift ? t('dispatch.courierOnShift') : t('dispatch.courierOffShift')" data-test="send-shift" />
                  <span data-test="send-active">{{ t('assignChoice.activeCount', { n: item.active_deliveries }) }}</span>
                </span>
              </button>
            </li>
          </ul>
        </template>
        <SelfDeliverButton :order-id="orderId" :disabled="busy" />
      </section>

      <section v-if="!store.assignDisabled" class="send__choice" data-test="send-outside">
        <h3 class="send__h3"><q-icon name="o_local_taxi" size="20px" /><span>{{ t('assignChoice.outside') }}</span></h3>
        <label class="send__field">
          <span>{{ t('assignChoice.nameLabel') }}</span>
          <input v-model="outsideName" type="text" autocomplete="off" maxlength="60" :placeholder="t('assignChoice.namePlaceholder')" data-test="send-outside-name" @keydown.enter.prevent="sendOutside()">
        </label>
        <label class="send__field">
          <span>{{ t('assignChoice.phoneLabel') }}</span>
          <PhoneInput v-model="outsidePhone" autocomplete="off" data-test="send-outside-phone" @keydown.enter.prevent="sendOutside()" />
        </label>
        <AppButton type="button" size="lg" block icon="o_local_taxi" :label="t('assignChoice.give')" :disabled="busy" :loading="store.pending === outsidePending" data-test="send-outside-submit" @click="sendOutside()" />
      </section>

      <p v-if="actionError" class="send__danger" role="alert" data-test="send-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ actionError }}</span>
      </p>
      <p class="send__muted" data-test="send-stays">{{ t('staffOrders.stays') }}</p>
      <router-link to="/staff/picking" class="send__link send__link--back" data-test="send-back-to-orders">
        <q-icon name="o_list_alt" size="20px" />
        <span>{{ t('staffOrders.backToOrders') }}</span>
      </router-link>
    </template>
  </section>
</template>

<style scoped>
.send { display: flex; flex-direction: column; gap: var(--space-3); margin: var(--space-3) var(--space-3) 0; padding: var(--space-4); background: var(--surface); border: 2px solid var(--primary); border-radius: var(--radius-md); }
.send__title { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-xl); font-weight: 800; line-height: 1.25; }
.send__h3 { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-md); font-weight: 700; line-height: 1.25; }
.send__muted, .send__danger, .send__ok { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.send__muted { color: var(--ink-2); font-size: var(--text-sm); }
.send__danger { color: var(--danger); }
.send__ok { color: var(--primary); font-weight: 600; }
.send__summary { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); }
.send__summary :deep(.app-button--block) { align-self: stretch; }
.send__who { margin: 0; font-size: var(--text-lg); font-weight: 700; }
.send__choice { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.send__couriers { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.send__courier { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-1); width: 100%; min-height: 64px; padding: var(--space-3); border: 2px solid var(--primary); border-radius: var(--radius-md); background: var(--primary-tint); color: var(--ink); font: inherit; text-align: left; cursor: pointer; }
.send__courier:disabled { opacity: 0.6; cursor: default; }
.send__courier:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.send__courier-name { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-lg); font-weight: 700; }
.send__courier-meta { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); color: var(--ink-2); font-size: var(--text-sm); }
.send__field { display: flex; flex-direction: column; gap: var(--space-1); font-weight: 600; font-size: var(--text-sm); }
.send__field input { min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-weight: 400; }
.send__link { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); color: var(--primary); font-weight: 600; text-decoration: none; }
.send__link--back { align-self: flex-start; font-weight: 700; }
.send__link--button { padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); }
.send__linkbox { align-self: stretch; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border-radius: var(--radius-lg); background: var(--surface-2); }
.send__url { margin: 0; font-size: var(--text-sm); overflow-wrap: anywhere; user-select: all; }
.send__buttons { display: flex; gap: var(--space-2); flex-wrap: wrap; }
</style>
