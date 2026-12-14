<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { useVoiceOrderStore } from '../../../core/stores/voiceOrder'
import { useCartStore } from '../../../core/stores/cart'
import { translateErrorCode } from '../../../core/i18n/errors'
import { formatPlacedTime } from '../../../core/domain/picking'

const { t, locale } = useI18n()
const router = useRouter()
const voice = useVoiceOrderStore()
const proposal = computed(() => voice.proposal)
const transcript = computed(() => voice.request?.transcript ?? '')
const actionError = computed(() => (voice.actionError ? translateErrorCode(t, voice.actionError) : ''))
const operatorMessage = computed(() => voice.request?.operator_message ?? null)
const placed = computed(() => voice.placed)
const notFound = computed(() => {
  const items = (proposal.value?.not_found ?? []).filter((item) => item.trim() !== '')
  return items.length === 0 ? '' : items.reduce((list, item) => t('voiceOrder.notFoundJoin', { list, item }))
})
const speaking = ref(false)
let player: HTMLAudioElement | null = null
let playerUrl: string | null = null
let spokenFor: string | null = null
const panel = ref<HTMLElement | null>(null)
let returnTo: HTMLElement | null = null
const focusable = 'button:not([disabled]), [href], input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

onMounted(async () => {
  returnTo = document.activeElement instanceof HTMLElement ? document.activeElement : null
  await nextTick()
  panel.value?.focus()
})

onBeforeUnmount(() => {
  stopSpeech()
  if (returnTo && returnTo.isConnected) returnTo.focus()
})

function stopSpeech() {
  player?.pause()
  player = null
  if (playerUrl) URL.revokeObjectURL(playerUrl)
  playerUrl = null
  speaking.value = false
}

async function speak() {
  if (speaking.value) {
    stopSpeech()
    return
  }
  const blob = await voice.loadSpeech()
  if (!blob || typeof Audio === 'undefined') return
  stopSpeech()
  playerUrl = URL.createObjectURL(blob)
  player = new Audio(playerUrl)
  player.onended = stopSpeech
  player.onerror = stopSpeech
  speaking.value = true
  try {
    await player.play()
  } catch {
    stopSpeech()
  }
}

watch(
  () => (voice.phase === 'proposal' && proposal.value ? `${proposal.value.id}:${proposal.value.revision ?? ''}` : null),
  (key) => {
    if (!key) {
      stopSpeech()
      return
    }
    if (key === spokenFor) return
    spokenFor = key
    void speak()
  },
  { immediate: true }
)

async function confirmOrder() {
  stopSpeech()
  await voice.confirm()
}

async function openOrder() {
  const order = voice.placed
  voice.startOver()
  if (order) await router.push({ name: 'customer-order', params: { id: order.order_id } })
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    voice.close()
    return
  }
  if (event.key !== 'Tab' || !panel.value) return
  const items = Array.from(panel.value.querySelectorAll<HTMLElement>(focusable))
  if (items.length === 0) {
    event.preventDefault()
    return
  }
  const first = items[0]!
  const last = items[items.length - 1]!
  const active = document.activeElement
  if (event.shiftKey && (active === first || active === panel.value)) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && active === last) {
    event.preventDefault()
    first.focus()
  }
}

async function addToCart() {
  stopSpeech()
  if (!(await voice.addToCart())) return
  await useCartStore().load()
  await router.push({ name: 'customer-cart' })
}
</script>

<template>
  <div class="vsheet" role="dialog" aria-modal="true" :aria-label="t('base.mic.label')" data-test="voice-sheet" @keydown="onKeydown">
    <div ref="panel" class="vsheet__panel" tabindex="-1">
      <div v-if="voice.phase === 'processing'" class="vsheet__state" aria-live="polite" data-test="voice-processing">
        <q-spinner size="32px" />
        <p class="vsheet__lead">{{ voice.request?.status === 'transcribed' ? t('voiceOrder.listening') : t('voiceOrder.received') }}</p>
      </div>
      <div v-else-if="voice.phase === 'needs_operator'" class="vsheet__state" aria-live="polite" data-test="voice-operator">
        <q-icon name="o_support_agent" size="32px" />
        <p class="vsheet__lead">{{ t('voiceOrder.operator') }}</p>
        <p class="vsheet__hint">{{ t('voiceOrder.operatorHint') }}</p>
        <p v-if="transcript" class="vsheet__hint" data-test="voice-transcript">{{ t('voiceOrder.transcript', { text: transcript }) }}</p>
        <p v-if="operatorMessage" class="vsheet__reply" data-test="voice-operator-message">{{ t('voiceOrder.operatorMessage', { text: operatorMessage.text, time: formatPlacedTime(operatorMessage.at, locale) }) }}</p>
      </div>
      <div v-else-if="voice.phase === 'placed' && placed" class="vsheet__state" role="status" data-test="voice-placed">
        <q-icon name="o_check_circle" size="56px" class="vsheet__ok" />
        <p class="vsheet__lead">{{ t('voiceOrder.placedTitle', { number: placed.order_number }) }}</p>
        <MoneyText :amount="placed.total" size="xl" />
        <p class="vsheet__hint">{{ t('voiceOrder.placedHint') }}</p>
      </div>
      <div v-else-if="voice.phase === 'closed'" class="vsheet__state" data-test="voice-closed">
        <q-icon name="o_info" size="32px" />
        <p class="vsheet__lead">{{ t('voiceOrder.closed') }}</p>
        <p v-if="operatorMessage" class="vsheet__reply" data-test="voice-operator-message">{{ t('voiceOrder.operatorMessage', { text: operatorMessage.text, time: formatPlacedTime(operatorMessage.at, locale) }) }}</p>
      </div>
      <template v-else-if="proposal">
        <div class="vsheet__head">
          <h2 class="vsheet__title">{{ t('voiceOrder.title') }}</h2>
          <button v-if="!voice.speechMissing" type="button" class="vsheet__listen" :aria-pressed="speaking ? 'true' : 'false'" data-test="voice-listen" @click="speak">
            <q-icon :name="speaking ? 'o_stop_circle' : 'o_volume_up'" size="24px" />
            <span>{{ speaking ? t('voiceOrder.stopListen') : t('voiceOrder.listen') }}</span>
          </button>
          <button type="button" class="vsheet__remove" :aria-label="t('voiceOrder.close')" data-test="voice-close" @click="voice.close()">
            <q-icon name="o_expand_more" size="24px" />
          </button>
        </div>
        <p v-if="transcript" class="vsheet__hint" data-test="voice-transcript">{{ t('voiceOrder.transcript', { text: transcript }) }}</p>
        <ul class="vsheet__lines" data-test="voice-lines">
          <li v-for="line in proposal.lines" :key="line.line_id" class="vsheet__line" :data-test="`voice-line-${line.line_id}`">
            <div v-if="line.status === 'sure'" class="vsheet__item">
              <img v-if="line.photo" :src="line.photo.thumb_url" alt="" class="vsheet__photo" loading="lazy">
              <span v-else class="vsheet__photo vsheet__photo--empty"><q-icon name="o_check_circle" size="24px" class="vsheet__ok" /></span>
              <span class="vsheet__text">
                <span class="vsheet__name">{{ line.name }}</span>
                <span class="vsheet__qty">{{ line.qty_text ?? t('voiceOrder.qty', { qty: line.qty ?? '', unit: line.unit ?? '' }) }}</span>
              </span>
              <MoneyText v-if="line.line_total !== null" :amount="line.line_total" size="sm" />
              <button type="button" class="vsheet__remove" :disabled="voice.busy" :aria-label="t('voiceOrder.removeLine', { name: line.name ?? line.phrase })" :data-test="`voice-remove-${line.line_id}`" @click="voice.removeLine(line.line_id)">
                <q-icon name="o_close" size="22px" />
              </button>
            </div>
            <template v-else-if="line.status === 'choice'">
              <span class="vsheet__name">
                <q-icon name="o_help_outline" size="18px" />
                <span>{{ t('voiceOrder.chooseOne') }}</span>
              </span>
              <span class="vsheet__qty">{{ line.phrase }}</span>
              <div class="vsheet__chips">
                <button
                  v-for="choice in line.choices.slice(0, 3)"
                  :key="choice.product_id"
                  type="button"
                  class="vsheet__chip"
                  :disabled="voice.choosingLine !== null"
                  :data-test="`voice-choice-${choice.product_id}`"
                  @click="voice.choose(line.line_id, choice.product_id)"
                >
                  <img v-if="choice.photo" :src="choice.photo.thumb_url" alt="" class="vsheet__photo" loading="lazy">
                  <span class="vsheet__text">
                    <span class="vsheet__name">{{ choice.name }}</span>
                    <MoneyText :amount="choice.price" size="sm" />
                  </span>
                </button>
              </div>
            </template>
            <div v-else class="vsheet__item vsheet__item--muted">
              <span class="vsheet__photo vsheet__photo--empty"><q-icon name="o_help_outline" size="24px" /></span>
              <span class="vsheet__text">
                <span class="vsheet__name">{{ line.status === 'unavailable' ? t('voiceOrder.unavailableLine', { phrase: line.phrase }) : t('voiceOrder.unknownLine', { phrase: line.phrase }) }}</span>
                <span v-if="line.status === 'unknown'" class="vsheet__qty">{{ t('voiceOrder.unknownHint') }}</span>
              </span>
              <button type="button" class="vsheet__remove" :disabled="voice.busy" :aria-label="t('voiceOrder.removeLine', { name: line.phrase })" :data-test="`voice-remove-${line.line_id}`" @click="voice.removeLine(line.line_id)">
                <q-icon name="o_close" size="22px" />
              </button>
            </div>
          </li>
        </ul>
        <div v-if="notFound" class="vsheet__missing" data-test="voice-not-found">
          <p class="vsheet__hint">{{ t('voiceOrder.notFound', { items: notFound }) }}</p>
          <AppButton :label="t('voiceOrder.askOperator')" variant="quiet" icon="o_support_agent" :loading="voice.action === 'operator'" :disabled="voice.busy" data-test="voice-not-found-operator" @click="voice.askOperator()" />
        </div>
        <dl class="vsheet__totals">
          <div class="vsheet__row"><dt>{{ t('voiceOrder.subtotal') }}</dt><dd><MoneyText :amount="proposal.subtotal" /></dd></div>
          <div v-if="proposal.delivery_fee !== null" class="vsheet__row"><dt>{{ t('voiceOrder.deliveryFee') }}</dt><dd><MoneyText :amount="proposal.delivery_fee" /></dd></div>
          <div v-if="proposal.total !== null" class="vsheet__row vsheet__row--total" data-test="voice-total"><dt>{{ t('voiceOrder.total') }}</dt><dd><MoneyText :amount="proposal.total" size="lg" /></dd></div>
        </dl>
        <p v-if="proposal.address_needed" class="vsheet__hint">{{ t('voiceOrder.addressNeeded') }}</p>
        <p v-if="proposal.unresolved > 0" class="vsheet__hint">{{ t('voiceOrder.unresolvedHint') }}</p>
        <p v-if="proposal.outside_zones" class="vsheet__error">{{ t('errors.order.outside_zones') }}</p>
        <p v-if="proposal.below_minimum" class="vsheet__error">{{ t('errors.order.below_minimum') }}</p>
        <p class="vsheet__hint">{{ proposal.can_confirm ? t('voiceOrder.confirmHint') : t('voiceOrder.confirmNote') }}</p>
      </template>
      <p v-if="actionError" class="vsheet__error" role="alert" data-test="voice-action-error">{{ actionError }}</p>
      <div v-if="proposal && voice.phase === 'proposal'" class="vsheet__actions">
        <AppButton
          v-if="proposal.can_confirm"
          :label="t('voiceOrder.confirm')"
          size="lg"
          block
          icon="o_check"
          :loading="voice.action === 'confirm'"
          :disabled="voice.busy"
          data-test="voice-confirm"
          @click="confirmOrder"
        />
        <AppButton
          :label="proposal.can_confirm ? t('voiceOrder.editInCart') : t('voiceOrder.addToCart')"
          :variant="proposal.can_confirm ? 'secondary' : 'primary'"
          :size="proposal.can_confirm ? 'md' : 'lg'"
          block
          icon="o_shopping_cart"
          :loading="voice.adding"
          :disabled="!proposal.can_add || voice.action !== null"
          data-test="voice-to-cart"
          @click="addToCart"
        />
        <div class="vsheet__pair">
          <AppButton :label="t('voiceOrder.sayMore')" variant="secondary" icon="o_mic" :disabled="voice.busy" data-test="voice-say-more" @click="voice.close()" />
          <AppButton :label="t('voiceOrder.cancel')" variant="secondary" icon="o_close" :loading="voice.action === 'cancel'" :disabled="voice.busy" data-test="voice-cancel" @click="voice.cancelProposal()" />
        </div>
        <AppButton :label="t('voiceOrder.askOperator')" variant="quiet" block icon="o_support_agent" :loading="voice.action === 'operator'" :disabled="voice.busy" data-test="voice-ask-operator" @click="voice.askOperator()" />
      </div>
      <div v-else-if="voice.phase === 'placed'" class="vsheet__actions">
        <AppButton :label="t('voiceOrder.viewOrder')" size="lg" block icon="o_receipt_long" data-test="voice-view-order" @click="openOrder" />
        <AppButton :label="t('voiceOrder.close')" variant="quiet" block data-test="voice-close" @click="voice.startOver()" />
      </div>
      <div v-else class="vsheet__actions">
        <AppButton v-if="voice.phase === 'needs_operator'" :label="t('voiceOrder.tryAgain')" size="lg" block icon="o_mic" data-test="voice-try-again" @click="voice.startOver()" />
        <AppButton :label="t('voiceOrder.close')" variant="quiet" block data-test="voice-close" @click="voice.close()" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.vsheet { position: fixed; inset: 0; z-index: 3000; display: flex; align-items: flex-end; background: color-mix(in srgb, var(--ink) 40%, transparent); }
.vsheet__panel { display: flex; flex-direction: column; gap: var(--space-3); width: 100%; max-height: 85vh; overflow-y: auto; box-sizing: border-box; padding: var(--space-4); padding-bottom: calc(var(--space-4) + env(safe-area-inset-bottom)); border-radius: var(--radius-lg) var(--radius-lg) 0 0; background: var(--surface); color: var(--ink); box-shadow: var(--shadow-2); }
.vsheet__state { display: flex; flex-direction: column; align-items: center; gap: var(--space-2); padding: var(--space-4) 0; text-align: center; }
.vsheet__lead { margin: 0; font-size: var(--text-lg); font-weight: 700; }
.vsheet__title { margin: 0; font-size: var(--text-xl); font-weight: 800; }
.vsheet__hint { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.vsheet__lines { display: flex; flex-direction: column; gap: var(--space-2); margin: 0; padding: 0; list-style: none; }
.vsheet__line { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); }
.vsheet__head { display: flex; align-items: center; gap: var(--space-2); }
.vsheet__head .vsheet__title { flex: 1; min-width: 0; }
.vsheet__listen { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--primary); border-radius: var(--radius-pill); background: var(--primary-tint); color: var(--primary); font: inherit; font-weight: 600; cursor: pointer; }
.vsheet__item { display: flex; align-items: center; gap: var(--space-3); min-height: 56px; }
.vsheet__item--muted { color: var(--ink-2); }
.vsheet__photo { flex: none; width: 48px; height: 48px; border-radius: var(--radius-md); background: var(--surface-2); object-fit: cover; }
.vsheet__photo--empty { display: inline-flex; align-items: center; justify-content: center; }
.vsheet__text { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; text-align: left; }
.vsheet__remove { flex: none; display: inline-flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); border: 0; border-radius: var(--radius-pill); background: var(--surface-2); color: var(--ink-2); cursor: pointer; }
.vsheet__remove:disabled { opacity: 0.5; }
.vsheet__pair { display: grid; grid-template-columns: 1fr 1fr; gap: var(--space-2); }
.vsheet__pair :deep(.app-button) { min-width: 0; padding: 0 var(--space-2); }
.vsheet__row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.vsheet__row dt, .vsheet__row dd { margin: 0; }
.vsheet__row--total { font-weight: 700; }
.vsheet__name { display: inline-flex; align-items: center; gap: var(--space-1); font-size: var(--text-md); font-weight: 600; }
.vsheet__name--muted { color: var(--ink-2); }
.vsheet__ok { color: var(--primary); }
.vsheet__qty { font-size: var(--text-sm); color: var(--ink-2); }
.vsheet__chips { display: flex; flex-direction: column; gap: var(--space-2); }
.vsheet__chip { display: flex; align-items: center; gap: var(--space-3); min-height: 56px; padding: var(--space-1) var(--space-3); border: 1px solid var(--primary); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; cursor: pointer; }
.vsheet__chip:disabled { opacity: 0.6; cursor: progress; }
.vsheet__totals { display: flex; flex-direction: column; gap: var(--space-1); margin: 0; }
.vsheet__reply { margin: 0; padding: var(--space-3); border-radius: var(--radius-md); background: var(--surface-2); color: var(--ink); font-size: var(--text-md); text-align: left; white-space: pre-line; }
.vsheet__missing { display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-1); padding: var(--space-2) var(--space-3); border-radius: var(--radius-md); background: var(--surface-2); }
.vsheet__panel:focus { outline: none; }
.vsheet__error { margin: 0; color: var(--danger); font-size: var(--text-sm); }
.vsheet__actions { display: flex; flex-direction: column; gap: var(--space-2); }
</style>
