<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from './AppButton.vue'
import { translateErrorCode } from '../../core/i18n/errors'
import { impersonationReturnPath, useSessionStore } from '../../core/stores/session'

const { t } = useI18n()
const session = useSessionStore()
const router = useRouter()
const errorText = computed(() => (session.impersonationError ? translateErrorCode(t, session.impersonationError) : ''))

async function stop() {
  if (await session.stopImpersonation()) await router.push(impersonationReturnPath)
}

onMounted(() => {
  void session.ensureLoaded()
})
</script>

<template>
  <div v-if="session.impersonator && session.me" class="impersonation-banner" role="status" data-test="impersonation-banner">
    <q-icon name="o_visibility" size="20px" class="impersonation-banner__icon" />
    <span class="impersonation-banner__text" data-test="impersonation-text">{{ t('impersonation.banner', { name: session.me.username ?? session.me.phone ?? '' }) }}</span>
    <span v-if="errorText" class="impersonation-banner__error" role="alert" data-test="impersonation-error">{{ errorText }}</span>
    <AppButton
      variant="secondary"
      icon="o_close"
      :label="t('impersonation.stop')"
      :loading="session.impersonationPending"
      data-test="impersonation-stop"
      @click="stop"
    />
  </div>
  <div v-else-if="session.impersonationNotice" class="impersonation-banner" role="status" data-test="impersonation-notice">
    <q-icon name="o_visibility_off" size="20px" class="impersonation-banner__icon" />
    <span class="impersonation-banner__text" data-test="impersonation-notice-text">{{ t('impersonation.ended') }}</span>
    <AppButton
      variant="secondary"
      icon="o_close"
      :label="t('impersonation.dismiss')"
      data-test="impersonation-dismiss"
      @click="session.dismissImpersonationNotice()"
    />
  </div>
</template>

<style scoped>
.impersonation-banner {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-4);
  background: var(--attention-tint);
  color: var(--ink);
  border-bottom: 2px solid var(--attention);
  font-size: var(--text-sm);
}
.impersonation-banner__icon { color: var(--attention); }
.impersonation-banner__text { flex: 1 1 auto; min-width: 0; font-weight: 600; }
.impersonation-banner__error { flex-basis: 100%; order: 3; color: var(--danger); }
</style>
