<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import type { DismissReason, VoiceCandidate } from '../../../core/api/voice'
import type { ProductCardData } from '../../../core/api/catalog'
import { formatMoneyAmount } from '../../../core/domain/money'
import { formatQty } from '../../../core/domain/quantity'
import { formatElapsed } from '../../../core/domain/elapsed'
import { formatDuration, lineState, replyMaxChars, replyValid, requestSource, startVoicePolling, voiceClockMs, voiceSearchDebounceMs, type DraftLine } from '../../../core/domain/voice'
import { useVoiceStore, type LiveQueueItem } from '../../../core/stores/voice'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import MoneyText from '../../base/MoneyText.vue'
import StatusPill from '../../base/StatusPill.vue'

const { t, locale } = useI18n()
const store = useVoiceStore()
const audio = ref<HTMLAudioElement | null>(null)
const playing = ref(false)
const rate = ref(1)
const current = ref(0)
const query = ref('')
const dismissOpen = ref(false)
const reasons: DismissReason[] = ['spam', 'duplicate', 'unclear', 'called_customer']
const audioFailed = ref(false)
const replyText = ref('')
let stop: (() => void) | null = null
let clock: ReturnType<typeof setInterval> | null = null
let searchTimer: ReturnType<typeof setTimeout> | null = null

const stateLook = { sure: { tone: 'done', icon: 'o_check_circle' }, choice: { tone: 'info', icon: 'o_rule' }, unknown: { tone: 'attention', icon: 'o_help_outline' } } as const

const detail = computed(() => store.detail)
const phone = computed(() => detail.value?.customer.phone ?? null)
const total = computed(() => formatDuration(detail.value?.duration_seconds ?? null))

function name(product: { name_uz: string; name_ru: string }): string {
  return locale.value === 'ru' ? product.name_ru : product.name_uz
}

function unitLabel(unit: string): string {
  return t(`units.${unit}`)
}

function ageLabel(item: LiveQueueItem): string {
  return item.age_minutes === 0 ? t('voiceConsole.ageNow') : formatElapsed(t, item.age_minutes)
}

function subtitle(item: LiveQueueItem): string {
  const source = requestSource(item)
  if (source === 'chat') return t('voiceConsole.chatMessage')
  if (source === 'text') return t('voiceConsole.textLines', { n: item.line_count })
  const duration = formatDuration(item.duration_seconds)
  if (item.unknown_count > 0 && item.new_customer) return t('voiceConsole.voiceUnknownNew', { duration, n: item.unknown_count })
  if (item.unknown_count > 0) return t('voiceConsole.voiceUnknown', { duration, n: item.unknown_count })
  if (item.new_customer) return t('voiceConsole.voiceNew', { duration })
  return t('voiceConsole.voicePlain', { duration })
}

function resultLabel(product: ProductCardData): string {
  return t('voiceConsole.result', { name: name(product), price: formatMoneyAmount(product.price), availability: t(`voiceConsole.availability.${product.availability}`) })
}

function lineQty(line: DraftLine): string {
  return formatQty(line.qty, unitLabel(line.product?.unit ?? 'piece'))
}

function candidateLabel(candidate: VoiceCandidate): string {
  return name(candidate)
}

function lineError(key: number): boolean {
  return store.lineErrors[key] !== undefined
}

const isChat = computed(() => detail.value?.reason === 'chat_message')
const inApp = computed(() => detail.value?.channel === 'app')
const replyCodes: Record<string, string> = { 'voice.claimed': 'replyClaimed', 'voice.not_waiting': 'replyNotWaiting', 'voice.reply_not_chat': 'replyNotChat', 'voice.reply_invalid': 'replyInvalid', 'validation.failed': 'replyInvalid' }
const replyErrorText = computed(() => t(`voiceConsole.${replyCodes[store.replyError ?? ''] ?? 'replyError'}`))
const replyDisabled = computed(() => store.readOnly || store.replyState === 'done' || !replyValid(replyText.value))

function sendReply() {
  void store.reply(replyText.value)
}

const seconds = computed(() => detail.value?.duration_seconds ?? 0)

function seek(event: Event) {
  const value = Number((event.target as HTMLInputElement).value)
  current.value = value
  if (audio.value) audio.value.currentTime = value
}

function togglePlay() {
  store.unlockAudio()
  const element = audio.value
  if (!element) return
  if (element.paused) {
    element.playbackRate = rate.value
    void element.play()?.catch(() => undefined)
  } else element.pause()
}

function toggleRate() {
  rate.value = rate.value === 1 ? 0.75 : 1
  if (audio.value) audio.value.playbackRate = rate.value
}

const rateText = computed(() => String(rate.value).replace('.', ','))
const rateLabel = computed(() => t('voiceConsole.speed', { rate: rateText.value }))

function open(id: string) {
  store.unlockAudio()
  dismissOpen.value = false
  playing.value = false
  audioFailed.value = false
  replyText.value = ''
  current.value = 0
  void store.open(id)
}

function dismiss(reason: DismissReason) {
  dismissOpen.value = false
  void store.dismiss(reason)
}

watch(query, (value) => {
  if (searchTimer !== null) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    searchTimer = null
    void store.search(value)
  }, voiceSearchDebounceMs)
})

function unlock() {
  store.unlockAudio()
}

onMounted(() => {
  window.addEventListener('pointerdown', unlock, { once: true })
  window.addEventListener('keydown', unlock, { once: true })
  void store.load()
  stop = startVoicePolling(() => store.checkVersion())
  clock = setInterval(() => store.tick(), voiceClockMs)
})

onBeforeUnmount(() => {
  window.removeEventListener('pointerdown', unlock)
  window.removeEventListener('keydown', unlock)
  stop?.()
  stop = null
  if (clock !== null) clearInterval(clock)
  clock = null
  if (searchTimer !== null) clearTimeout(searchTimer)
  searchTimer = null
  store.close()
})
</script>

<template>
  <q-page class="voice" :class="{ 'voice--open': store.openId !== null }">
    <header class="voice__head">
      <h1 class="voice__title" data-test="voice-title">{{ t('voiceConsole.title') }}</h1>
      <span class="voice__waiting" data-test="voice-waiting">
        <q-icon name="o_schedule" size="16px" />
        <span>{{ t('voiceConsole.waiting', { n: store.count }) }}</span>
      </span>
    </header>

    <div class="voice__grid">
      <section class="voice__queue" :aria-label="t('voiceConsole.queue')" data-test="voice-queue">
        <p v-if="store.queueState === 'loading' || store.queueState === 'idle'" class="voice__muted" data-test="voice-loading">
          <q-spinner size="20px" />
          <span>{{ t('voiceConsole.loading') }}</span>
        </p>
        <div v-else-if="store.queueState === 'error'" class="voice__error" role="alert" data-test="voice-error">
          <q-icon name="o_error" size="20px" />
          <span>{{ t('voiceConsole.loadError') }}</span>
          <AppButton variant="secondary" :label="t('voiceConsole.retry')" data-test="voice-retry" @click="store.load()" />
        </div>
        <template v-else>
          <p v-if="store.refreshFailed" class="voice__error" role="status" data-test="voice-refresh-error">
            <q-icon name="o_sync_problem" size="20px" />
            <span>{{ t('voiceConsole.refreshError') }}</span>
          </p>
          <EmptyState v-if="store.items.length === 0" :text="t('voiceConsole.empty')" data-test="voice-empty" />
          <button
            v-for="item in store.items"
            :key="item.id"
            type="button"
            class="voice__item"
            :class="{ 'voice__item--active': store.openId === item.id }"
            :aria-pressed="store.openId === item.id"
            :data-test="`queue-${item.id}`"
            @click="open(item.id)"
          >
            <span class="voice__item-top">
              <span class="voice__item-name">{{ item.customer.first_name ?? item.customer.phone ?? t('voiceConsole.noName') }}</span>
              <span class="voice__age" :class="{ 'voice__age--late': item.attention }" :data-attention="item.attention" data-test="queue-age">
                <q-icon :name="item.attention ? 'o_warning' : 'o_schedule'" size="14px" />
                <span>{{ ageLabel(item) }}</span>
              </span>
            </span>
            <span class="voice__muted" data-test="queue-sub">{{ subtitle(item) }}</span>
          </button>
        </template>
      </section>

      <section class="voice__request" :aria-label="t('voiceConsole.request')" data-test="voice-request">
        <AppButton class="voice__back" variant="quiet" icon="o_arrow_back" :label="t('voiceConsole.back')" data-test="voice-back" @click="store.close()" />
        <EmptyState v-if="store.openId === null" :text="t('voiceConsole.pickOne')" />
        <p v-else-if="store.detailState === 'loading'" class="voice__muted" data-test="detail-loading">
          <q-spinner size="20px" />
          <span>{{ t('voiceConsole.loading') }}</span>
        </p>
        <p v-else-if="store.detailState === 'error'" class="voice__error" role="alert" data-test="detail-error">
          <q-icon name="o_error" size="20px" />
          <span>{{ t('voiceConsole.detailError') }}</span>
        </p>
        <template v-else-if="detail">
          <div v-if="store.claimedBy !== null" class="voice__warn" role="alert" data-test="claimed-warning">
            <q-icon name="o_lock" size="20px" />
            <span>{{ t('voiceConsole.claimedBy', { name: store.claimedBy || t('voiceConsole.noName') }) }}</span>
            <AppButton variant="secondary" :label="t('voiceConsole.takeover')" :loading="store.claimPending" data-test="takeover" @click="store.open(detail.id, true)" />
          </div>
          <p v-else-if="detail.status !== 'needs_operator' && store.sendState !== 'done' && store.dismissState !== 'done'" class="voice__warn" role="status" data-test="not-waiting">
            <q-icon name="o_info" size="20px" />
            <span>{{ t('voiceConsole.notWaiting') }}</span>
          </p>

          <div v-if="detail.kind === 'voice' && detail.audio_url && !audioFailed" class="voice__player" data-test="audio-player">
            <audio ref="audio" :src="detail.audio_url" preload="metadata" @play="playing = true" @pause="playing = false" @ended="playing = false" @error="audioFailed = true" @timeupdate="current = audio?.currentTime ?? 0" />
            <button type="button" class="voice__play" :aria-label="playing ? t('voiceConsole.pause') : t('voiceConsole.play')" data-test="audio-play" @click="togglePlay">
              <q-icon :name="playing ? 'o_pause' : 'o_play_arrow'" size="22px" />
            </button>
            <input class="voice__bar" type="range" min="0" :max="seconds" step="0.1" :value="current" :aria-label="t('voiceConsole.progress')" aria-valuemin="0" :aria-valuemax="seconds" :aria-valuenow="Math.round(current)" :aria-valuetext="t('voiceConsole.time', { current: formatDuration(current), total })" data-test="audio-seek" @input="seek">
            <span class="voice__time" data-test="audio-time">{{ t('voiceConsole.time', { current: formatDuration(current), total }) }}</span>
            <button type="button" class="voice__rate" :aria-label="t('voiceConsole.speedLabel', { rate: rateText })" :aria-pressed="rate !== 1" data-test="audio-rate" @click="toggleRate">{{ rateLabel }}</button>
          </div>
          <p v-else-if="detail.kind === 'voice' && detail.audio_deleted_at" class="voice__muted" role="status" data-test="audio-deleted">{{ t('voiceConsole.audioDeleted') }}</p>
          <p v-else-if="detail.kind === 'voice'" class="voice__muted" role="status" data-test="no-audio">{{ t('voiceConsole.noAudio') }}</p>

          <div class="voice__transcript">
            <div class="voice__label" data-test="transcript-label">{{ detail.kind === 'text' ? t('voiceConsole.typedText') : t('voiceConsole.transcript') }}</div>
            <div class="voice__said" data-test="transcript">{{ detail.transcript ?? t('voiceConsole.noTranscript') }}</div>
          </div>
          <div v-if="isChat" class="voice__reply" data-test="reply-box">
            <label class="voice__label" for="voice-reply">{{ t('voiceConsole.replyLabel') }}</label>
            <textarea id="voice-reply" v-model="replyText" class="voice__textarea" rows="3" :maxlength="replyMaxChars" :placeholder="t('voiceConsole.replyPlaceholder')" :disabled="store.readOnly || store.replyState === 'done'" data-test="reply-text" />
            <span v-if="inApp" class="voice__muted" data-test="reply-app-hint">{{ t('voiceConsole.replyAppHint') }}</span>
            <span class="voice__muted voice__counter" aria-live="polite" data-test="reply-counter">{{ t('voiceConsole.replyCounter', { n: replyText.length, max: replyMaxChars }) }}</span>
            <AppButton type="button" :label="t('voiceConsole.replySend')" icon="o_send" :loading="store.replyState === 'pending'" :disabled="replyDisabled" data-test="reply-send" @click="sendReply" />
            <p v-if="store.replyState === 'done'" class="voice__done" role="status" data-test="reply-done">
              <q-icon name="o_check_circle" size="18px" />
              <span>{{ t('voiceConsole.replySent') }}</span>
            </p>
            <p v-else-if="store.replyKeptOpen" class="voice__done" role="status" data-test="reply-kept-open">
              <q-icon name="o_check_circle" size="18px" />
              <span>{{ t('voiceConsole.replySentOpen') }}</span>
            </p>
            <p v-else-if="store.replyState === 'error'" class="voice__error" role="alert" data-test="reply-error">
              <q-icon name="o_error" size="18px" />
              <span>{{ replyErrorText }}</span>
            </p>
          </div>


          <EmptyState v-if="store.lines.length === 0" :text="t('voiceConsole.emptyLines')" data-test="lines-empty" />
          <div v-else class="voice__table-wrap">
            <table class="voice__table" data-test="lines">
              <thead>
                <tr>
                  <th>{{ t('voiceConsole.colPhrase') }}</th>
                  <th>{{ t('voiceConsole.colProduct') }}</th>
                  <th>{{ t('voiceConsole.colQty') }}</th>
                  <th>{{ t('voiceConsole.colState') }}</th>
                  <th />
                </tr>
              </thead>
              <tbody role="radiogroup" :aria-label="t('voiceConsole.selectLine')">
                <tr
                  v-for="line in store.lines"
                  :key="line.key"
                  :class="{ 'voice__row--selected': store.selectedKey === line.key, 'voice__row--error': lineError(line.key) }"
                  :data-test="`line-${line.key}`"
                  @click="store.select(line.key)"
                >
                  <td class="voice__phrase">
                    <button type="button" role="radio" class="voice__pick" :aria-checked="store.selectedKey === line.key" :data-test="`select-${line.key}`" @click.stop="store.select(line.key)">{{ line.phrase ?? t('voiceConsole.added') }}</button>
                  </td>
                  <td>
                    <div v-if="lineState(line) !== 'sure' || line.candidates.length > 1" class="voice__chips">
                      <button
                        v-for="candidate in line.candidates"
                        :key="candidate.product_id"
                        type="button"
                        class="voice__chip"
                        :class="{ 'voice__chip--on': line.product?.product_id === candidate.product_id }"
                        :aria-pressed="line.product?.product_id === candidate.product_id"
                        :disabled="store.readOnly"
                        :data-test="`candidate-${candidate.product_id}`"
                        @click.stop="store.pickCandidate(line.key, candidate.product_id)"
                      >
                        {{ candidateLabel(candidate) }}
                      </button>
                    </div>
                    <span v-if="line.product && (lineState(line) === 'sure' && line.candidates.length <= 1)" data-test="line-product">{{ name(line.product) }}</span>
                    <span v-else-if="lineState(line) === 'unknown'" class="voice__muted">{{ t('voiceConsole.unknownHint') }}</span>
                    <span v-if="lineError(line.key)" class="voice__error" data-test="line-error">{{ t('voiceConsole.lineError') }}</span>
                  </td>
                  <td>
                    <div class="voice__qty">
                      <button type="button" class="voice__step" :aria-label="t('voiceConsole.less')" :disabled="store.readOnly" data-test="qty-down" @click.stop="store.stepQty(line.key, -1)"><q-icon name="o_remove" size="18px" /></button>
                      <span class="voice__qty-text" data-test="qty">{{ lineQty(line) }}</span>
                      <button type="button" class="voice__step" :aria-label="t('voiceConsole.more')" :disabled="store.readOnly" data-test="qty-up" @click.stop="store.stepQty(line.key, 1)"><q-icon name="o_add" size="18px" /></button>
                    </div>
                  </td>
                  <td>
                    <StatusPill :tone="stateLook[lineState(line)].tone" :icon="stateLook[lineState(line)].icon" :label="t(`voiceConsole.state.${lineState(line)}`)" data-test="line-state" />
                  </td>
                  <td>
                    <button type="button" class="voice__step" :aria-label="t('voiceConsole.remove')" :disabled="store.readOnly" data-test="line-remove" @click.stop="store.removeLine(line.key)"><q-icon name="o_delete" size="18px" /></button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="voice__hint" data-test="learn-hint">
            <q-icon name="o_lightbulb" size="18px" />
            <span>{{ t('voiceConsole.learnHint') }}</span>
          </p>
          <p v-if="store.saveState === 'pending'" class="voice__muted" role="status" data-test="save-pending">{{ t('voiceConsole.saving') }}</p>
          <p v-else-if="store.saveState === 'error'" class="voice__error" role="alert" data-test="save-error">
            <q-icon name="o_error" size="18px" />
            <span>{{ t('voiceConsole.saveError') }}</span>
          </p>
        </template>
      </section>

      <aside v-if="store.openId !== null && detail" class="voice__side" data-test="voice-side">
        <label class="voice__label" for="voice-search">{{ t('voiceConsole.search') }}</label>
        <input id="voice-search" v-model="query" class="voice__input" type="search" :placeholder="t('voiceConsole.searchPlaceholder')" data-test="search" @keydown.enter.prevent>
        <p v-if="store.searchState === 'loading'" class="voice__muted" data-test="search-loading">{{ t('voiceConsole.searching') }}</p>
        <p v-else-if="store.searchState === 'error'" class="voice__error" role="alert" data-test="search-error">{{ t('voiceConsole.searchError') }}</p>
        <EmptyState v-else-if="store.searchState === 'ready' && store.searchResults.length === 0" :text="t('voiceConsole.searchEmpty')" data-test="search-empty" />
        <ul v-else class="voice__results">
          <li v-for="product in store.searchResults" :key="product.id" class="voice__result" :data-test="`result-${product.id}`">
            <span>{{ resultLabel(product) }}</span>
            <AppButton variant="secondary" :label="t('voiceConsole.choose')" :disabled="store.readOnly || product.availability === 'out'" :data-test="`choose-${product.id}`" @click="store.addProduct(product)" />
          </li>
        </ul>

        <div class="voice__footer">
          <div class="voice__summary" data-test="summary">
            <span>{{ t('voiceConsole.footer', { ready: store.summary.ready, unresolved: store.summary.unresolved }) }}</span>
            <MoneyText :amount="store.summary.total" size="lg" data-test="summary-total" />
          </div>
          <p v-if="store.sendState === 'done'" class="voice__done" role="status" data-test="send-done">
            <q-icon name="o_check_circle" size="18px" />
            <span>{{ store.sendResult?.already_sent ? t('voiceConsole.alreadySent') : t('voiceConsole.sent') }}</span>
          </p>
          <p v-if="store.sendState === 'error'" class="voice__error" role="alert" data-test="send-error">
            <q-icon name="o_error" size="18px" />
            <span>{{ t('voiceConsole.sendError') }}</span>
          </p>
          <AppButton block size="lg" :label="t('voiceConsole.send')" :loading="store.sendState === 'pending'" :disabled="!store.sendable || store.sendState === 'done'" data-test="send" @click="store.send()" />
          <a v-if="phone" class="voice__call" :href="`tel:${phone}`" data-test="call">
            <q-icon name="o_call" size="18px" />
            <span>{{ t('voiceConsole.call') }}</span>
          </a>
          <AppButton variant="quiet" block :label="t('voiceConsole.dismiss')" :disabled="store.readOnly" :loading="store.dismissState === 'pending'" data-test="dismiss" @click="dismissOpen = !dismissOpen" />
          <div v-if="dismissOpen" class="voice__reasons" data-test="dismiss-menu">
            <AppButton v-for="reason in reasons" :key="reason" variant="secondary" block :label="t(`voiceConsole.dismissReason.${reason}`)" :data-test="`dismiss-${reason}`" @click="dismiss(reason)" />
          </div>
          <p v-if="store.dismissState === 'done'" class="voice__done" role="status" data-test="dismiss-done">{{ t('voiceConsole.dismissed') }}</p>
          <p v-if="store.dismissState === 'error'" class="voice__error" role="alert" data-test="dismiss-error">{{ t('voiceConsole.dismissError') }}</p>
          <p class="voice__muted" data-test="confirm-note">{{ inApp ? t('voiceConsole.confirmNoteApp') : t('voiceConsole.confirmNote') }}</p>
        </div>
      </aside>
    </div>
  </q-page>
</template>

<style scoped>
.voice { padding: var(--space-3); display: flex; flex-direction: column; gap: var(--space-4); }
.voice__head { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3); }
.voice__title { margin: 0; font-size: var(--text-2xl); font-weight: 800; line-height: 1.2; }
.voice__waiting { display: inline-flex; align-items: center; gap: var(--space-1); min-height: 28px; padding: 0 var(--space-3); border-radius: var(--radius-pill); background: var(--attention-tint); color: var(--attention); font-size: var(--text-sm); font-weight: 700; }
.voice__grid { display: flex; flex-direction: column; gap: var(--space-4); }
.voice__queue { display: flex; flex-direction: column; gap: var(--space-2); }
.voice__item { text-align: left; font: inherit; color: var(--ink); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); padding: var(--space-3); display: flex; flex-direction: column; gap: var(--space-1); min-height: var(--touch); }
.voice__item--active { border: 2px solid var(--primary); }
.voice__item-top { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); }
.voice__item-name { font-size: var(--text-md); font-weight: 700; }
.voice__age { display: inline-flex; align-items: center; gap: var(--space-1); min-height: 24px; padding: 0 var(--space-2); border-radius: var(--radius-pill); background: var(--info-tint); color: var(--info); font-size: var(--text-xs); font-weight: 700; }
.voice__age--late { background: var(--attention); color: var(--ink-inverse); }
.voice__request { background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-3); min-width: 0; }
.voice__side { display: flex; flex-direction: column; gap: var(--space-3); min-width: 0; }
.voice__muted { color: var(--ink-2); font-size: var(--text-sm); margin: 0; display: flex; align-items: center; gap: var(--space-2); }
.voice__error { color: var(--danger); margin: 0; display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; }
.voice__done { color: var(--primary); margin: 0; display: flex; align-items: center; gap: var(--space-2); }
.voice__warn { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; padding: var(--space-2) var(--space-3); border-radius: var(--radius-md); background: var(--attention-tint); color: var(--attention); }
.voice__player { display: flex; align-items: center; gap: var(--space-3); background: var(--ground); border-radius: var(--radius-md); padding: var(--space-2) var(--space-3); }
.voice__play { width: var(--touch); height: var(--touch); border-radius: var(--radius-pill); border: 0; background: var(--primary); color: var(--ink-inverse); display: flex; align-items: center; justify-content: center; flex: none; }
.voice__bar { flex: 1 1 auto; min-width: 0; min-height: var(--touch); accent-color: var(--primary); }
.voice__time { font-size: var(--text-sm); font-weight: 700; font-variant-numeric: tabular-nums; }
.voice__rate { min-height: var(--touch); padding: 0 var(--space-3); border-radius: var(--radius-sm); border: 1px solid var(--line-strong); background: var(--surface); font: inherit; font-size: var(--text-sm); font-weight: 700; color: var(--ink); }
.voice__transcript { display: flex; flex-direction: column; gap: var(--space-1); }
.voice__label { font-size: var(--text-xs); font-weight: 700; color: var(--ink-2); }
.voice__said { font-size: var(--text-md); line-height: 1.5; font-weight: 500; }
.voice__reply { display: flex; flex-direction: column; gap: var(--space-2); }
.voice__textarea { min-height: calc(var(--touch) * 2); padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); border: 1px solid var(--line-strong); font: inherit; background: var(--surface); color: var(--ink); resize: vertical; }
.voice__counter { align-self: flex-end; font-variant-numeric: tabular-nums; }
.voice__table-wrap { overflow-x: auto; }
.voice__table { width: 100%; min-width: 520px; border-collapse: collapse; font-size: var(--text-sm); }
.voice__table th { text-align: left; color: var(--ink-2); font-size: var(--text-xs); font-weight: 700; padding: var(--space-2); border-bottom: 1px solid var(--line); }
.voice__table td { padding: var(--space-2); border-bottom: 1px solid var(--line); vertical-align: middle; }
.voice__row--selected { background: var(--primary-tint); }
.voice__row--error td { border-bottom-color: var(--danger); }
.voice__phrase { color: var(--ink-2); }
.voice__pick { min-height: var(--touch); width: 100%; text-align: left; font: inherit; color: inherit; background: transparent; border: 0; border-radius: var(--radius-sm); padding: 0 var(--space-1); }
.voice__pick:focus-visible { outline: 2px solid var(--primary); }
.voice__chips { display: flex; flex-wrap: wrap; gap: var(--space-1); }
.voice__chip { min-height: var(--touch); padding: 0 var(--space-3); border-radius: var(--radius-pill); border: 1px solid var(--line-strong); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-sm); }
.voice__chip--on { background: var(--primary-tint); color: var(--primary); border-color: var(--primary); font-weight: 700; }
.voice__qty { display: flex; align-items: center; gap: var(--space-1); }
.voice__qty-text { min-width: 56px; text-align: center; font-weight: 600; font-variant-numeric: tabular-nums; }
.voice__step { width: var(--touch); height: var(--touch); border-radius: var(--radius-sm); border: 1px solid var(--line); background: var(--surface); color: var(--ink); display: flex; align-items: center; justify-content: center; }
.voice__hint { display: flex; gap: var(--space-2); align-items: flex-start; margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.voice__input { min-height: var(--touch); padding: 0 var(--space-3); border-radius: var(--radius-sm); border: 1px solid var(--line-strong); font: inherit; background: var(--surface); color: var(--ink); }
.voice__results { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.voice__result { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); padding: var(--space-2) 0; border-bottom: 1px solid var(--line); font-size: var(--text-sm); }
.voice__footer { display: flex; flex-direction: column; gap: var(--space-2); position: sticky; bottom: 0; background: var(--ground); padding: var(--space-2) 0; }
.voice__summary { display: flex; justify-content: space-between; align-items: center; gap: var(--space-2); font-weight: 600; }
.voice__call { min-height: var(--touch); display: flex; align-items: center; justify-content: center; gap: var(--space-2); border: 1px solid var(--line-strong); border-radius: var(--radius-md); color: var(--ink); text-decoration: none; font-weight: 600; }
.voice__reasons { display: flex; flex-direction: column; gap: var(--space-2); }
.voice__back { align-self: flex-start; }
.voice__request { display: none; }
.voice--open .voice__request { display: flex; }
.voice--open .voice__queue { display: none; }
@media (min-width: 1024px) {
  .voice__grid { display: grid; grid-template-columns: minmax(230px, 1fr) minmax(420px, 3fr) minmax(260px, 1.4fr); align-items: start; }
  .voice__back { display: none; }
  .voice__request, .voice--open .voice__request { display: flex; }
  .voice--open .voice__queue { display: flex; }
}
</style>
