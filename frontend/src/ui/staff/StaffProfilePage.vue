<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../base/AppButton.vue'
import StatusPill from '../base/StatusPill.vue'
import { useSessionStore } from '../../core/stores/session'
import { useTelegramLinkStore } from '../../core/stores/telegramLink'
import { translateErrorCode } from '../../core/i18n/errors'
import { countdownParts, secondsLeft } from '../../core/domain/countdown'

const { t } = useI18n()
const session = useSessionStore()
const link = useTelegramLinkStore()
const now = ref(Date.now())
const confirming = ref(false)
const timer = setInterval(() => {
  now.value = Date.now()
}, 1000)
onUnmounted(() => clearInterval(timer))

const linked = computed(() => session.me?.telegram_linked === true)
const remaining = computed(() => (link.link ? secondsLeft(link.link.expires_at, now.value) : 0))
const countdown = computed(() => countdownParts(remaining.value))
const expired = computed(() => link.link !== null && remaining.value === 0)
const errorText = computed(() => (link.error ? translateErrorCode(t, link.error) : ''))

async function requestCode() {
  now.value = Date.now()
  await link.requestCode()
}

async function confirmUnlink() {
  if (await link.unlink()) confirming.value = false
}
</script>

<template>
  <q-page class="staff-profile">
    <h1 class="staff-profile__title">{{ t('staffProfile.title') }}</h1>
    <section class="staff-profile__card" :aria-label="t('staffProfile.telegram')">
      <h2 class="staff-profile__heading">{{ t('staffProfile.telegram') }}</h2>
      <StatusPill
        v-if="linked"
        data-test="telegram-status"
        tone="done"
        icon="link"
        :label="t('staffProfile.linked')"
      />
      <StatusPill v-else data-test="telegram-status" tone="neutral" icon="link_off" :label="t('staffProfile.notLinked')" />

      <div v-if="link.link && !linked" class="staff-profile__code" data-test="link-code-block">
        <p class="staff-profile__label">{{ t('staffProfile.codeLabel') }}</p>
        <p class="staff-profile__value" data-test="link-code">{{ link.link.code }}</p>
        <p v-if="expired" class="staff-profile__expired" role="alert" data-test="link-expired">{{ t('staffProfile.expired') }}</p>
        <p v-else data-test="link-countdown">{{ t('staffProfile.expiresIn', countdown) }}</p>
        <a
          v-if="link.link.deep_link && !expired"
          class="staff-profile__deep-link"
          data-test="deep-link"
          :href="link.link.deep_link"
          target="_blank"
          rel="noopener"
        >{{ t('staffProfile.openBot') }}</a>
        <div v-else-if="!expired" data-test="link-instructions">
          <p>{{ t('staffProfile.instructions') }}</p>
          <p class="staff-profile__value" data-test="link-command">{{ t('staffProfile.command', { code: link.link.code }) }}</p>
        </div>
        <AppButton
          v-if="!expired"
          variant="quiet"
          block
          data-test="link-checked"
          :label="t('staffProfile.checked')"
          :loading="session.loadingMe"
          @click="link.refreshLinked()"
        />
      </div>

      <p v-if="errorText" class="staff-profile__error" role="alert" data-test="link-error">{{ errorText }}</p>
      <p v-if="link.unlinked && !linked" role="status" data-test="unlinked">{{ t('staffProfile.unlinked') }}</p>

      <div v-if="linked" class="staff-profile__actions">
        <div v-if="confirming" class="staff-profile__confirm" data-test="unlink-confirm">
          <p>{{ t('staffProfile.unlinkConfirm') }}</p>
          <AppButton variant="danger" block data-test="unlink-yes" :label="t('staffProfile.unlinkYes')" :loading="link.unlinkPending" @click="confirmUnlink" />
          <AppButton variant="quiet" block data-test="unlink-cancel" :label="t('staffProfile.cancel')" @click="confirming = false" />
        </div>
        <AppButton v-else variant="secondary" block icon="link_off" data-test="unlink" :label="t('staffProfile.unlink')" @click="confirming = true" />
      </div>
      <AppButton
        v-else
        variant="primary"
        block
        icon="send"
        data-test="link-request"
        :label="link.link ? t('staffProfile.newCode') : t('staffProfile.link')"
        :loading="link.pending"
        @click="requestCode"
      />
    </section>
  </q-page>
</template>

<style scoped>
.staff-profile { padding: var(--space-4); max-width: 480px; margin: 0 auto; }
.staff-profile__title { font-size: var(--text-xl); margin: 0 0 var(--space-4); }
.staff-profile__card {
  display: flex; flex-direction: column; gap: var(--space-3); align-items: flex-start;
  padding: var(--space-4); border-radius: var(--radius-md); background: var(--surface);
}
.staff-profile__card > :deep(.app-button), .staff-profile__actions, .staff-profile__code, .staff-profile__confirm { width: 100%; }
.staff-profile__confirm { display: flex; flex-direction: column; gap: var(--space-2); }
.staff-profile__heading { font-size: var(--text-lg); margin: 0; }
.staff-profile__label { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.staff-profile__value { margin: 0; font-size: var(--text-xl); font-weight: 700; letter-spacing: 0.08em; font-variant-numeric: tabular-nums; }
.staff-profile__expired, .staff-profile__error { color: var(--danger); }
.staff-profile__deep-link {
  display: flex; align-items: center; justify-content: center; min-height: var(--touch); margin: var(--space-2) 0;
  border-radius: var(--radius-md); background: var(--primary); color: var(--ink-inverse); font-weight: 600; text-decoration: none;
}
</style>
