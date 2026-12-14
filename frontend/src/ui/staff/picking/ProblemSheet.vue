<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { PickLine } from '../../../core/api/picking'
import type { StaffProduct } from '../../../core/api/sales'
import { chatRoles, hasAnyRole } from '../../../core/auth/access'
import { telLink } from '../../../core/domain/adminOrders'
import { canPickLess, shortRange } from '../../../core/domain/picking'
import { notFoundOptions } from '../../../core/domain/substitution'
import { formatQty, milliToText, toMilli } from '../../../core/domain/quantity'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useOrderChatStore } from '../../../core/stores/orderChat'
import { useSessionStore } from '../../../core/stores/session'
import { useSubstituteSearchStore } from '../../../core/stores/substituteSearch'
import AppButton from '../../base/AppButton.vue'
import MicButton from '../../base/MicButton.vue'
import QtyStepper from '../../base/QtyStepper.vue'
import OrderChatPanel from '../../chat/OrderChatPanel.vue'
import WeighPad from './WeighPad.vue'

const props = withDefaults(
  defineProps<{
    line: PickLine
    name: string
    policy: string | null
    excludeIds: string[]
    orderId: string
    orderNumber: number
    customerName?: string | null | undefined
    customerPhone?: string | null | undefined
    policyText?: string | null | undefined
  }>(),
  { customerName: null, customerPhone: null, policyText: null }
)
const emit = defineEmits<{ out: []; substitute: [productId: string, qty: string]; less: [qty: string]; cancel: [] }>()
const { t, locale } = useI18n()
const search = useSubstituteSearchStore()
const chat = useOrderChatStore()
const session = useSessionStore()
const step = ref<'choose' | 'less' | 'search' | 'qty'>('choose')
const chosen = ref<StaffProduct | null>(null)
const qty = ref(1)
const options = computed(() => notFoundOptions(props.policy))
const unitLabel = computed(() => t(`cart.units.${props.line.unit}`))
const title = computed(() => t('picking.problem.title', { name: props.name, qty: formatQty(props.line.requested_qty, unitLabel.value) }))
const lessAllowed = computed(() => canPickLess(props.line))
const range = computed(() => shortRange(props.line))
const lessQty = ref(range.value.max)
const chatAllowed = computed(() => hasAnyRole(session.roles ?? null, chatRoles))

const voiceOpen = ref(false)
const panelOpen = ref(false)
const introSent = ref(false)
const voiceSent = ref(false)
const now = ref(Date.now())
let ownedSession = -1
let opening = false
let stopped = false
let ticker: ReturnType<typeof setInterval> | null = null

const chatMine = computed(() => chat.orderId === props.orderId && chat.side === 'staff')
const chatReady = computed(() => chatMine.value && chat.state === 'ready')
const chatFailed = computed(() => chatMine.value && chat.state === 'error')
const voiceItems = computed(() => (chatMine.value ? chat.outbox.filter((item) => item.kind === 'voice') : []))
const sendingVoice = computed(() => voiceItems.value.some((item) => item.status === 'sending'))
const failedVoice = computed(() => voiceItems.value.find((item) => item.status === 'failed') ?? null)
const elapsed = computed(() => (chat.recordPhase === 'recording' ? (now.value - chat.recordStartedAt) / 1000 : 0))
const micState = computed(() => (chat.voiceProblem ? 'error' : chat.recordPhase === 'idle' ? 'idle' : 'recording'))
const micHint = computed(() => (chat.voiceProblem ? t(`chat.voiceProblem.${chat.voiceProblem}`) : chat.recordPhase === 'idle' ? t('chat.micHint') : t('chat.recording')))

function nameOf(product: StaffProduct) {
  return locale.value === 'ru' ? product.name_ru : product.name_uz
}
function startLess() {
  lessQty.value = range.value.max
  step.value = 'less'
}
function submitLess() {
  emit('less', milliToText(toMilli(lessQty.value)))
}
function startSearch() {
  search.reset()
  step.value = 'search'
}
function choose(product: StaffProduct) {
  chosen.value = product
  qty.value = Number(product.step) || 1
  step.value = 'qty'
}
function submit(value: string) {
  if (chosen.value) emit('substitute', chosen.value.id, value)
}
const weighLine = computed<PickLine | null>(() =>
  chosen.value
    ? { ...props.line, product_id: chosen.value.id, name_uz: chosen.value.name_uz, name_ru: chosen.value.name_ru, unit: chosen.value.unit, step: chosen.value.step, is_weighed: true, unit_price: chosen.value.price }
    : null
)

async function ensureChat() {
  if (chatMine.value || opening || stopped) return
  opening = true
  const pending = chat.open(props.orderId, 'staff')
  ownedSession = chat.session
  try {
    await pending
  } finally {
    opening = false
  }
}
function openVoice() {
  voiceOpen.value = true
  void ensureChat()
}
function startVoice() {
  if (!chatReady.value || !chat.canSend) return
  voiceSent.value = false
  if (!introSent.value) chat.setVoicePreface(t('picking.problem.voiceIntro', { name: props.name }))
  void chat.startRecording()
}
function openPanel() {
  if (chat.recordPhase !== 'idle') chat.cancelRecording()
  panelOpen.value = true
}
function closePanel() {
  panelOpen.value = false
}

watch(
  () => chat.voicePreface,
  (value, before) => {
    if (before && value === null && chatMine.value) introSent.value = true
  }
)
watch(
  () => [chat.session, voiceItems.value.length] as const,
  ([sessionNow, count], [sessionBefore, countBefore]) => {
    if (sessionNow === sessionBefore && count < countBefore && !failedVoice.value) voiceSent.value = true
  }
)
watch(
  () => [chat.orderId, panelOpen.value] as const,
  ([orderId, panel]) => {
    if (orderId === null && !panel && voiceOpen.value && !stopped) void ensureChat()
  }
)
watch(
  () => chat.recordPhase,
  (phase) => {
    if (ticker) clearInterval(ticker)
    ticker = null
    if (phase === 'recording') {
      now.value = Date.now()
      ticker = setInterval(() => (now.value = Date.now()), 250)
    }
  }
)

onBeforeUnmount(() => {
  stopped = true
  if (ticker) clearInterval(ticker)
  if (!panelOpen.value && chat.session === ownedSession) chat.close()
})
</script>

<template>
  <div class="sheet" role="dialog" :aria-label="title" data-test="sub-sheet">
    <h2 class="sheet__title" data-test="problem-title">{{ title }}</h2>
    <template v-if="step === 'choose'">
      <AppButton v-if="lessAllowed" size="lg" block variant="secondary" icon="o_remove_circle_outline" :label="t('picking.problem.less')" data-test="problem-less" @click="startLess" />
      <p v-else-if="line.is_weighed" class="sheet__hint" data-test="problem-weigh-hint"><q-icon name="o_scale" size="18px" />{{ t('picking.problem.weighHint') }}</p>
      <AppButton v-if="options.includes('out')" size="lg" block variant="secondary" icon="o_remove_shopping_cart" :label="t('picking.problem.none')" data-test="sub-out" @click="emit('out')" />
      <AppButton v-if="options.includes('substitute')" size="lg" block icon="o_swap_horiz" :label="t('picking.problem.substitute')" data-test="sub-offer" @click="startSearch" />
      <section class="sheet__contact" data-test="problem-contact">
        <h3 class="sheet__h">{{ t('picking.problem.contact') }}</h3>
        <div class="sheet__tiles">
          <a v-if="customerPhone" class="sheet__tile" :href="telLink(customerPhone)" data-test="problem-call"><q-icon name="o_call" size="26px" />{{ t('picking.problem.call') }}</a>
          <button v-if="chatAllowed" type="button" class="sheet__tile" :class="{ 'sheet__tile--on': voiceOpen }" :aria-pressed="voiceOpen" data-test="problem-voice" @click="openVoice"><q-icon name="o_mic" size="26px" />{{ t('picking.problem.voice') }}</button>
          <button v-if="chatAllowed" type="button" class="sheet__tile" :disabled="sendingVoice" data-test="problem-write" @click="openPanel"><q-icon name="o_edit" size="26px" />{{ t('picking.problem.write') }}</button>
        </div>
        <div v-if="voiceOpen" class="sheet__voice" data-test="problem-voice-panel">
          <p v-if="chatFailed" class="sheet__problem" role="alert" data-test="problem-chat-error"><q-icon name="o_error" size="18px" />{{ chat.errorCode && chat.errorCode !== 'unknown' ? translateErrorCode(t, chat.errorCode) : t('picking.problem.chatError') }}</p>
          <p v-else-if="!chatReady" class="sheet__muted" role="status" data-test="problem-chat-loading"><q-spinner size="18px" />{{ t('chat.loading') }}</p>
          <p v-else-if="!chat.canSend" class="sheet__muted" role="status" data-test="problem-chat-closed"><q-icon name="o_lock" size="18px" />{{ t(`chat.closed.${chat.closedReason ?? 'closed'}`) }}</p>
          <MicButton v-else :state="micState" :elapsed-seconds="elapsed" :hint="micHint" data-test="problem-mic" @start="startVoice" @stop="chat.stopRecording()" @cancel="chat.cancelRecording()" />
          <p v-if="sendingVoice" class="sheet__muted" role="status" data-test="problem-voice-sending"><q-icon name="o_schedule" size="18px" />{{ t('chat.sending') }}</p>
          <div v-else-if="failedVoice" class="sheet__failed" role="alert" data-test="problem-voice-failed">
            <span class="sheet__problem"><q-icon name="o_error" size="18px" />{{ failedVoice.errorCode && failedVoice.errorCode !== 'unknown' ? translateErrorCode(t, failedVoice.errorCode) : t('chat.failed') }}</span>
            <AppButton variant="secondary" icon="o_refresh" :label="t('chat.resend')" data-test="problem-voice-resend" @click="chat.retry(failedVoice.clientId)" />
          </div>
          <p v-else-if="voiceSent" class="sheet__sent" role="status" data-test="problem-voice-sent"><q-icon name="o_check_circle" size="18px" />{{ t('picking.problem.voiceSent') }}</p>
        </div>
        <p v-if="policyText" class="sheet__muted" data-test="problem-policy"><q-icon name="o_info" size="16px" />{{ policyText }}</p>
      </section>
      <AppButton variant="secondary" block :label="t('picking.sub.cancel')" data-test="sub-cancel" @click="emit('cancel')" />
    </template>
    <template v-else-if="step === 'less'">
      <span class="sheet__hint">{{ t('picking.problem.lessHint') }}</span>
      <QtyStepper v-model="lessQty" class="sheet__stepper" :step="range.step" :min="range.min" :max="range.max" :removable="false" :unit-label="unitLabel" :group-label="t('picking.problem.lessHint')" data-test="problem-less-qty" />
      <AppButton size="lg" block :label="t('picking.problem.lessConfirm', { qty: formatQty(lessQty, unitLabel) })" data-test="problem-less-submit" @click="submitLess" />
      <AppButton variant="secondary" block :label="t('picking.sub.back')" data-test="problem-less-back" @click="step = 'choose'" />
    </template>
    <template v-else-if="step === 'search'">
      <input
        class="sheet__search"
        type="search"
        :placeholder="t('picking.sub.search')"
        :aria-label="t('picking.sub.search')"
        :value="search.query"
        data-test="sub-search"
        @input="search.search(($event.target as HTMLInputElement).value, excludeIds)"
        @keydown.enter.prevent
      >
      <p v-if="search.state === 'loading'" data-test="sub-searching">{{ t('picking.sub.searching') }}</p>
      <p v-else-if="search.state === 'error'" role="alert" data-test="sub-search-error">{{ t('picking.sub.searchError') }}</p>
      <p v-else-if="search.state === 'ready' && search.items.length === 0" data-test="sub-search-empty">{{ t('picking.sub.searchEmpty') }}</p>
      <button v-for="product in search.items" :key="product.id" type="button" class="sheet__result" data-test="sub-result" @click="choose(product)">{{ nameOf(product) }}</button>
      <AppButton variant="secondary" block :label="t('picking.sub.back')" data-test="sub-back" @click="step = 'choose'" />
    </template>
    <template v-else-if="chosen && !chosen.is_weighed">
      <span class="sheet__chosen" data-test="sub-chosen">{{ nameOf(chosen) }}</span>
      <QtyStepper v-model="qty" :step="Number(chosen.step) || 1" :min="Number(chosen.step) || 1" :unit-label="t(`cart.units.${chosen.unit}`)" :group-label="t('picking.sub.qty')" data-test="sub-qty" />
      <AppButton size="lg" block :label="t('picking.sub.submit')" data-test="sub-submit" @click="submit(milliToText(toMilli(qty)))" />
      <AppButton variant="secondary" block :label="t('picking.sub.back')" @click="step = 'search'" />
    </template>
  </div>
  <WeighPad v-if="step === 'qty' && chosen && chosen.is_weighed && weighLine" :line="weighLine" :name="nameOf(chosen)" :overweight-pct="null" @submit="submit" @cancel="step = 'search'" />
  <OrderChatPanel v-if="panelOpen" :order-id="orderId" :order-number="orderNumber" :customer-name="customerName" :draft="t('picking.problem.draft', { name })" @close="closePanel" />
</template>

<style scoped>
.sheet { position: fixed; left: 0; right: 0; bottom: 0; z-index: 10; display: flex; flex-direction: column; gap: var(--space-3); max-height: 92dvh; overflow-y: auto; overscroll-behavior: contain; padding: var(--space-4) var(--space-4) calc(var(--space-5) + env(safe-area-inset-bottom)); background: var(--surface); border-top: 1px solid var(--line); border-radius: var(--radius-lg) var(--radius-lg) 0 0; box-shadow: var(--shadow-2); }
.sheet__title { margin: 0; font-size: var(--text-lg); font-weight: 700; }
.sheet__h { margin: 0; font-size: var(--text-sm); font-weight: 700; color: var(--ink-2); }
.sheet__hint { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-md); font-weight: 600; color: var(--ink-2); }
.sheet__contact { display: flex; flex-direction: column; gap: var(--space-2); padding-top: var(--space-3); border-top: 1px solid var(--line); }
.sheet__tiles { display: flex; gap: var(--space-2); }
.sheet__tile { flex: 1 1 0; min-width: 0; min-height: 72px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: var(--space-1); padding: var(--space-2) var(--space-1); border: 1px solid var(--primary); border-radius: var(--radius-md); background: var(--surface); color: var(--primary); font: inherit; font-size: var(--text-sm); font-weight: 700; text-align: center; text-decoration: none; cursor: pointer; }
.sheet__tile--on { background: var(--primary-tint); }
.sheet__tile:disabled { opacity: 0.5; cursor: not-allowed; }
.sheet__tile:focus-visible { outline: 2px solid var(--primary); }
.sheet__voice { display: flex; flex-direction: column; align-items: center; gap: var(--space-2); padding: var(--space-3) 0 var(--space-1); }
.sheet__muted { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); }
.sheet__sent { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-sm); font-weight: 700; color: var(--primary); }
.sheet__problem { display: flex; align-items: center; gap: var(--space-1); margin: 0; font-size: var(--text-sm); font-weight: 600; color: var(--danger); }
.sheet__failed { display: flex; flex-direction: column; align-items: center; gap: var(--space-1); }
.sheet__stepper { align-self: center; }
.sheet__search { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); font: inherit; }
.sheet__result { min-height: var(--touch); text-align: left; padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); font: inherit; font-weight: 600; }
.sheet__chosen { font-size: var(--text-lg); font-weight: 700; }
</style>
