<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import MicButton, { type MicState } from '../../base/MicButton.vue'
import AppButton from '../../base/AppButton.vue'
import VoiceProposalSheet from './VoiceProposalSheet.vue'
import { useVoiceOrderStore } from '../../../core/stores/voiceOrder'
import { useSessionStore } from '../../../core/stores/session'
import { customerSignInPath, isCustomer } from '../../../core/auth/access'
import { cartOwner } from '../../../core/domain/cart'

const { t, locale } = useI18n()
const voice = useVoiceOrderStore()
const session = useSessionStore()
const signedIn = computed(() => isCustomer(session.roles))
const now = ref(Date.now())
let ticker: ReturnType<typeof setInterval> | null = null
let mounted = false

watch(() => cartOwner(session.status, session.me?.id ?? null, session.roles), (owner) => {
    voice.syncOwner(owner)
    if (mounted) void voice.attach()
  },
  { immediate: true }
)
watch(locale, (value) => voice.setLocale(value), { immediate: true })

const micState = computed<MicState>(() => {
  if (voice.phase === 'recording' || voice.phase === 'starting') return 'recording'
  if (voice.phase === 'sending') return 'sending'
  if (voice.phase === 'error') return 'error'
  return 'idle'
})
const elapsed = computed(() => (voice.phase === 'recording' ? Math.max(0, (now.value - voice.startedAt) / 1000) : 0))
const problem = computed(() => {
  if (!voice.problem) return undefined
  if (voice.problem === 'too_short' && voice.permissionAsked) return t('voiceOrder.permissionGranted')
  return t(`voiceOrder.problems.${voice.problem}`)
})

watch(
  () => voice.phase,
  (phase) => {
    if (phase === 'recording' && ticker === null) {
      now.value = Date.now()
      ticker = setInterval(() => (now.value = Date.now()), 250)
    } else if (phase !== 'recording' && ticker !== null) {
      clearInterval(ticker)
      ticker = null
    }
  },
  { immediate: true }
)

onMounted(() => {
  mounted = true
  void voice.attach()
})

onUnmounted(() => {
  mounted = false
  voice.pausePolling()
  if (ticker !== null) clearInterval(ticker)
  ticker = null
  voice.cancelRecording()
})
</script>

<template>
  <div class="hvoice">
    <template v-if="signedIn">
      <MicButton floating :state="micState" :elapsed-seconds="elapsed" :hint="problem" @start="voice.startRecording()" @stop="voice.stopRecording()" @cancel="voice.cancelRecording()" />
      <button v-if="voice.banner" type="button" class="hvoice__banner" :data-test="`voice-banner-${voice.banner}`" @click="voice.reopen()">
        <q-icon :name="voice.banner === 'ready' ? 'o_shopping_basket' : 'o_hourglass_empty'" size="20px" />
        <span>{{ voice.banner === 'ready' ? t('voiceOrder.bannerReady') : t('voiceOrder.bannerWaiting') }}</span>
      </button>
      <AppButton v-if="voice.canRetry" :label="t('voiceOrder.retry')" variant="secondary" icon="o_refresh" data-test="voice-retry" @click="voice.retry()" />
    </template>
    <template v-else>
      <MicButton disabled :hint="t('voiceOrder.signIn')" />
      <router-link :to="customerSignInPath" class="hvoice__signin" data-test="voice-sign-in">{{ t('voiceOrder.signInAction') }}</router-link>
    </template>
    <VoiceProposalSheet v-if="voice.sheetOpen" />
  </div>
</template>

<style scoped>
.hvoice { display: flex; flex-direction: column; align-items: center; gap: var(--space-2); }
.hvoice__signin { display: inline-flex; align-items: center; min-height: var(--touch); padding: 0 var(--space-3); border-radius: var(--radius-md); background: var(--surface); color: var(--ink); font-weight: 600; text-decoration: none; }
.hvoice__signin:focus-visible { outline: 2px solid var(--ink-inverse); }
.hvoice__banner { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); padding: 0 var(--space-3); border: 0; border-radius: var(--radius-pill); background: var(--surface); color: var(--ink); font: inherit; font-weight: 600; cursor: pointer; }
.hvoice__banner:focus-visible { outline: 2px solid var(--ink-inverse); }
</style>
