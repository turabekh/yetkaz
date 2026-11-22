<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { useVoiceOrderStore } from '../../../core/stores/voiceOrder'
import { translateErrorCode } from '../../../core/i18n/errors'
import { formatPlacedTime } from '../../../core/domain/picking'

const { t, locale } = useI18n()
const router = useRouter()
const voice = useVoiceOrderStore()
const proposal = computed(() => voice.proposal)
const transcript = computed(() => voice.request?.transcript ?? '')
const actionError = computed(() => (voice.actionError ? translateErrorCode(t, voice.actionError) : ''))
const operatorMessage = computed(() => voice.request?.operator_message ?? null)
const panel = ref<HTMLElement | null>(null)
let returnTo: HTMLElement | null = null
const focusable = 'button:not([disabled]), [href], input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

onMounted(async () => {
  returnTo = document.activeElement instanceof HTMLElement ? document.activeElement : null
  await nextTick()
  panel.value?.focus()
})

onBeforeUnmount(() => {
  if (returnTo && returnTo.isConnected) returnTo.focus()
})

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
  if (await voice.addToCart()) await router.push({ name: 'customer-cart' })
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
        <p v-if="operatorMessage" class="vsheet__reply" data-test="voice-operator-message">{{ t('voiceOrder.operatorMessage', { text: operatorMessage.text, time: formatPlacedTime(operatorMessage.at, locale) }) }}</p>
      </div>
      <div v-else-if="voice.phase === 'closed'" class="vsheet__state" data-test="voice-closed">
        <q-icon name="o_info" size="32px" />
        <p class="vsheet__lead">{{ t('voiceOrder.closed') }}</p>
        <p v-if="operatorMessage" class="vsheet__reply" data-test="voice-operator-message">{{ t('voiceOrder.operatorMessage', { text: operatorMessage.text, time: formatPlacedTime(operatorMessage.at, locale) }) }}</p>
      </div>
      <template v-else-if="proposal">
        <h2 class="vsheet__title">{{ t('voiceOrder.title') }}</h2>
        <p v-if="transcript" class="vsheet__hint" data-test="voice-transcript">{{ t('voiceOrder.transcript', { text: transcript }) }}</p>
        <ul class="vsheet__lines" data-test="voice-lines">
          <li v-for="line in proposal.lines" :key="line.line_id" class="vsheet__line" :data-test="`voice-line-${line.line_id}`">
            <template v-if="line.status === 'sure'">
              <div class="vsheet__row">
                <span class="vsheet__name">
                  <q-icon name="o_check_circle" size="18px" class="vsheet__ok" />
                  <span>{{ line.name }}</span>
                </span>
                <MoneyText v-if="line.line_total !== null" :amount="line.line_total" size="sm" />
              </div>
              <span class="vsheet__qty">{{ line.qty_text ?? t('voiceOrder.qty', { qty: line.qty ?? '', unit: line.unit ?? '' }) }}</span>
            </template>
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
                  <span>{{ choice.name }}</span>
                  <MoneyText :amount="choice.price" size="sm" />
                </button>
              </div>
            </template>
            <span v-else class="vsheet__name vsheet__name--muted">
              <q-icon name="o_report_gmailerrorred" size="18px" />
              <span>{{ line.status === 'unavailable' ? t('voiceOrder.unavailableLine', { phrase: line.phrase }) : t('voiceOrder.unknownLine', { phrase: line.phrase }) }}</span>
            </span>
          </li>
        </ul>
        <dl class="vsheet__totals">
          <div class="vsheet__row"><dt>{{ t('voiceOrder.subtotal') }}</dt><dd><MoneyText :amount="proposal.subtotal" /></dd></div>
          <div v-if="proposal.delivery_fee !== null" class="vsheet__row"><dt>{{ t('voiceOrder.deliveryFee') }}</dt><dd><MoneyText :amount="proposal.delivery_fee" /></dd></div>
          <div v-if="proposal.total !== null" class="vsheet__row vsheet__row--total" data-test="voice-total"><dt>{{ t('voiceOrder.total') }}</dt><dd><MoneyText :amount="proposal.total" size="lg" /></dd></div>
        </dl>
        <p v-if="proposal.address_needed" class="vsheet__hint">{{ t('voiceOrder.addressNeeded') }}</p>
        <p v-if="proposal.unresolved > 0" class="vsheet__hint">{{ t('voiceOrder.unresolvedHint') }}</p>
        <p class="vsheet__hint">{{ t('voiceOrder.confirmNote') }}</p>
      </template>
      <p v-if="actionError" class="vsheet__error" role="alert" data-test="voice-action-error">{{ actionError }}</p>
      <div class="vsheet__actions">
        <AppButton
          v-if="proposal && voice.phase === 'proposal'"
          :label="t('voiceOrder.addToCart')"
          size="lg"
          block
          icon="o_shopping_cart"
          :loading="voice.adding"
          :disabled="!proposal.can_add"
          data-test="voice-to-cart"
          @click="addToCart"
        />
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
.vsheet__line { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); }
.vsheet__row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.vsheet__row dt, .vsheet__row dd { margin: 0; }
.vsheet__row--total { font-weight: 700; }
.vsheet__name { display: inline-flex; align-items: center; gap: var(--space-1); font-weight: 600; }
.vsheet__name--muted { color: var(--ink-2); }
.vsheet__ok { color: var(--primary); }
.vsheet__qty { font-size: var(--text-sm); color: var(--ink-2); }
.vsheet__chips { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.vsheet__chip { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--primary); border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); font: inherit; cursor: pointer; }
.vsheet__chip:disabled { opacity: 0.6; cursor: progress; }
.vsheet__totals { display: flex; flex-direction: column; gap: var(--space-1); margin: 0; }
.vsheet__reply { margin: 0; padding: var(--space-3); border-radius: var(--radius-md); background: var(--surface-2); color: var(--ink); font-size: var(--text-md); text-align: left; white-space: pre-line; }
.vsheet__panel:focus { outline: none; }
.vsheet__error { margin: 0; color: var(--danger); font-size: var(--text-sm); }
.vsheet__actions { display: flex; flex-direction: column; gap: var(--space-2); }
</style>
