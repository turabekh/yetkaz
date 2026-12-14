<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../base/AppButton.vue'
import EmptyState from '../base/EmptyState.vue'
import MicButton from '../base/MicButton.vue'
import type { ChatMessage } from '../../core/api/orderChat'
import { telLink } from '../../core/domain/adminOrders'
import { chatTextMax, formatChatDuration, formatChatTime } from '../../core/domain/orderChat'
import { translateErrorCode } from '../../core/i18n/errors'
import { useOrderChatStore, type ChatSide } from '../../core/stores/orderChat'

const props = withDefaults(defineProps<{ orderId: string; side?: ChatSide; mic?: boolean; initialDraft?: string | undefined }>(), { side: 'customer', mic: true, initialDraft: undefined })

const { t, locale } = useI18n()
const chat = useOrderChatStore()
const draft = ref(props.initialDraft ?? '')
const list = ref<HTMLElement | null>(null)
const now = ref(Date.now())
const playingId = ref<string | null>(null)
const loadingAudioId = ref<string | null>(null)
const audioErrorId = ref<string | null>(null)
const urls = new Map<string, string>()
let player: HTMLAudioElement | null = null
let ticker: ReturnType<typeof setInterval> | null = null
let stopped = false

const canType = computed(() => chat.state === 'ready' && chat.canSend)
const draftOk = computed(() => draft.value.trim().length > 0 && draft.value.trim().length <= chatTextMax)
const elapsed = computed(() => (chat.recordPhase === 'recording' ? (now.value - chat.recordStartedAt) / 1000 : 0))
const micState = computed(() => (chat.voiceProblem ? 'error' : chat.recordPhase === 'idle' ? 'idle' : 'recording'))
const micHint = computed(() => (chat.voiceProblem ? t(`chat.voiceProblem.${chat.voiceProblem}`) : chat.recordPhase === 'idle' ? t('chat.micHint') : t('chat.recording')))
const total = computed(() => chat.messages.length + chat.pending.length)

function scrollToEnd() {
  void nextTick(() => {
    const element = list.value
    if (element) element.scrollTop = element.scrollHeight
  })
}

function send() {
  if (!draftOk.value) return
  if (chat.sendText(draft.value)) draft.value = ''
}

function stopPlayer() {
  player?.pause()
  player = null
  playingId.value = null
}

async function toggle(message: ChatMessage) {
  if (playingId.value === message.id) return stopPlayer()
  stopPlayer()
  audioErrorId.value = null
  let url = urls.get(message.id)
  if (!url) {
    loadingAudioId.value = message.id
    const blob = await chat.loadAudio(message)
    if (stopped) return
    loadingAudioId.value = null
    if (!blob) {
      audioErrorId.value = message.id
      return
    }
    url = URL.createObjectURL(blob)
    urls.set(message.id, url)
  }
  const current = new Audio(url)
  player = current
  playingId.value = message.id
  current.onended = () => {
    if (player === current) stopPlayer()
  }
  try {
    await current.play()
  } catch {
    if (player === current) {
      stopPlayer()
      audioErrorId.value = message.id
    }
  }
}

watch(() => [props.orderId, props.side] as const, ([orderId, side]) => void chat.open(orderId, side), { immediate: true })
watch(total, scrollToEnd)
watch(() => chat.state, scrollToEnd)
watch(() => chat.recordPhase, (phase) => {
  if (ticker) clearInterval(ticker)
  ticker = null
  if (phase === 'recording') {
    now.value = Date.now()
    ticker = setInterval(() => (now.value = Date.now()), 250)
  }
})

onMounted(scrollToEnd)
onBeforeUnmount(() => {
  stopped = true
  if (ticker) clearInterval(ticker)
  stopPlayer()
  urls.forEach((url) => URL.revokeObjectURL(url))
  urls.clear()
  chat.close()
})
</script>

<template>
  <section class="chat" data-test="chat-thread">
    <p v-if="chat.state === 'loading' || chat.state === 'idle'" class="chat__status" role="status" data-test="chat-loading">
      <q-spinner size="20px" />
      <span>{{ t('chat.loading') }}</span>
    </p>
    <div v-else-if="chat.state === 'error'" class="chat__status chat__status--error" role="alert" data-test="chat-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ chat.errorCode && chat.errorCode !== 'unknown' ? translateErrorCode(t, chat.errorCode) : t('chat.loadError') }}</span>
      <AppButton variant="secondary" size="lg" :label="t('chat.retry')" data-test="chat-retry" @click="chat.reload()" />
    </div>
    <template v-else>
      <div ref="list" class="chat__list" role="log" aria-live="polite" data-test="chat-list">
        <EmptyState v-if="total === 0" icon="o_chat" :text="t('chat.empty')" data-test="chat-empty" />
        <div v-for="message in chat.messages" :key="message.id" class="chat__row" :class="message.mine ? 'chat__row--mine' : 'chat__row--theirs'" data-test="chat-message" :data-mine="message.mine ? 'true' : 'false'">
          <div class="chat__bubble">
            <span v-if="!message.mine" class="chat__from">{{ t(`chat.from.${message.sender}`) }}</span>
            <div v-if="message.kind === 'voice'" class="chat__voice">
              <button type="button" class="chat__play" :aria-label="playingId === message.id ? t('chat.pause') : t('chat.play')" :disabled="loadingAudioId === message.id" data-test="chat-play" @click="toggle(message)">
                <q-spinner v-if="loadingAudioId === message.id" size="24px" />
                <q-icon v-else :name="playingId === message.id ? 'o_pause' : 'o_play_arrow'" size="32px" />
              </button>
              <span class="chat__voice-text">
                <span>{{ t('chat.voice') }}</span>
                <span class="chat__duration" data-test="chat-duration">{{ formatChatDuration(message.duration_ms) }}</span>
              </span>
            </div>
            <p v-else class="chat__text">{{ message.text }}</p>
            <p v-if="audioErrorId === message.id" class="chat__problem" role="alert"><q-icon name="o_error" size="16px" />{{ t('chat.audioError') }}</p>
          </div>
          <span class="chat__meta">
            <span data-test="chat-time">{{ formatChatTime(message.created_at, locale) }}</span>
            <span v-if="message.mine && message.read" class="chat__read" data-test="chat-read"><q-icon name="o_done_all" size="16px" />{{ t('chat.read') }}</span>
          </span>
        </div>
        <div v-for="item in chat.pending" :key="item.clientId" class="chat__row chat__row--mine" data-test="chat-outgoing" :data-status="item.status">
          <div class="chat__bubble chat__bubble--pending">
            <div v-if="item.kind === 'voice'" class="chat__voice">
              <q-icon name="o_mic" size="28px" />
              <span class="chat__voice-text">
                <span>{{ t('chat.voice') }}</span>
                <span class="chat__duration">{{ formatChatDuration(item.durationMs) }}</span>
              </span>
            </div>
            <p v-else class="chat__text">{{ item.text }}</p>
          </div>
          <span v-if="item.status === 'sending'" class="chat__meta" role="status"><q-icon name="o_schedule" size="16px" />{{ t('chat.sending') }}</span>
          <div v-else class="chat__failed" role="alert" data-test="chat-failed">
            <span class="chat__problem"><q-icon name="o_error" size="16px" />{{ item.errorCode && item.errorCode !== 'unknown' ? translateErrorCode(t, item.errorCode) : t('chat.failed') }}</span>
            <AppButton variant="secondary" icon="o_refresh" :label="t('chat.resend')" data-test="chat-resend" @click="chat.retry(item.clientId)" />
          </div>
        </div>
      </div>
      <div v-if="!chat.canSend" class="chat__closed" role="status" data-test="chat-closed">
        <q-icon name="o_lock" size="20px" />
        <span>{{ t(`chat.closed.${chat.closedReason ?? 'closed'}`) }}</span>
        <a v-if="side === 'customer' && chat.storePhone" class="chat__call" :href="telLink(chat.storePhone)" data-test="chat-call"><q-icon name="o_call" size="20px" />{{ t('chat.call') }}</a>
      </div>
      <div v-else class="chat__composer" data-test="chat-composer">
        <div class="chat__write">
          <input v-model="draft" class="chat__input" type="text" enterkeyhint="send" :maxlength="chatTextMax" :placeholder="t('chat.placeholder')" :aria-label="t('chat.placeholder')" :disabled="!canType" data-test="chat-input" @keydown.enter.prevent="send()">
          <AppButton size="lg" icon="o_send" icon-only :label="t('chat.send')" :disabled="!draftOk" data-test="chat-send" @click="send()" />
        </div>
        <MicButton v-if="mic" :state="micState" :elapsed-seconds="elapsed" :hint="micHint" data-test="chat-mic" @start="chat.startRecording()" @stop="chat.stopRecording()" @cancel="chat.cancelRecording()" />
      </div>
    </template>
  </section>
</template>

<style scoped>
.chat { display: flex; flex-direction: column; flex: 1; min-height: 0; background: var(--ground); }
.chat__status { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; padding: var(--space-4); }
.chat__status--error { color: var(--danger); }
.chat__list { display: flex; flex-direction: column; gap: var(--space-3); flex: 1; min-height: 0; padding: var(--space-4); overflow-y: auto; overscroll-behavior: contain; }
.chat__row { display: flex; flex-direction: column; gap: var(--space-1); max-width: 85%; }
.chat__row--mine { align-self: flex-end; align-items: flex-end; }
.chat__row--theirs { align-self: flex-start; align-items: flex-start; }
.chat__bubble { display: flex; flex-direction: column; gap: var(--space-1); padding: var(--space-2) var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); color: var(--ink); }
.chat__row--mine .chat__bubble { background: var(--primary-tint); border-color: var(--primary-tint); }
.chat__bubble--pending { opacity: 0.7; }
.chat__from { font-size: var(--text-xs); font-weight: 700; color: var(--ink-2); }
.chat__text { margin: 0; font-size: var(--text-lg); line-height: 1.35; white-space: pre-wrap; overflow-wrap: anywhere; }
.chat__voice { display: flex; align-items: center; gap: var(--space-3); min-width: 160px; }
.chat__voice-text { display: flex; flex-direction: column; font-weight: 600; }
.chat__duration { font-size: var(--text-sm); color: var(--ink-2); font-variant-numeric: tabular-nums; }
.chat__play { display: inline-flex; align-items: center; justify-content: center; width: var(--touch-lg); height: var(--touch-lg); padding: 0; border: 0; border-radius: var(--radius-pill); background: var(--primary); color: var(--ink-inverse); cursor: pointer; }
.chat__meta { display: flex; align-items: center; gap: var(--space-2); font-size: var(--text-xs); color: var(--ink-2); }
.chat__read { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--primary); font-weight: 600; }
.chat__failed { display: flex; flex-direction: column; align-items: flex-end; gap: var(--space-1); }
.chat__problem { display: flex; align-items: center; gap: var(--space-1); margin: 0; font-size: var(--text-sm); font-weight: 600; color: var(--danger); }
.chat__closed { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; padding: var(--space-3) var(--space-4); border-top: 1px solid var(--line); background: var(--surface); font-weight: 600; }
.chat__call { display: flex; align-items: center; justify-content: center; gap: var(--space-2); width: 100%; min-height: var(--touch-lg); border: 1px solid var(--primary); border-radius: var(--radius-md); color: var(--primary); font-weight: 700; text-decoration: none; }
.chat__composer { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-3) var(--space-4) calc(var(--space-3) + env(safe-area-inset-bottom)); border-top: 1px solid var(--line); background: var(--surface); }
.chat__write { display: flex; align-items: center; gap: var(--space-2); }
.chat__input { flex: 1; min-width: 0; min-height: var(--touch-lg); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-lg); }
</style>
