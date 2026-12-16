<script setup lang="ts">
import { watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import AppButton from '../base/AppButton.vue'
import { usePlatformStore } from '../../core/stores/platform'

const { t } = useI18n()
const platform = usePlatformStore()
const route = useRoute()
const router = useRouter()

watch(
  () => platform.session,
  (session) => {
    if (session === 'notHere' && route.meta.platform !== 'notHere') void router.replace({ name: 'platform-not-here' })
    if (session === 'signedOut' && route.meta.platform === 'member') void router.replace({ name: 'platform-login' })
  }
)

async function signOut() {
  await platform.logout()
  await router.replace({ name: 'platform-login' })
}
</script>

<template>
  <div class="platform-layout">
    <header class="platform-layout__header">
      <span class="platform-layout__title" data-test="platform-title">{{ t('platform.title') }}</span>
      <span v-if="platform.session === 'signedIn'" class="platform-layout__user">
        <span data-test="platform-username" class="platform-layout__name">{{ platform.username }}</span>
        <AppButton
          data-test="platform-sign-out"
          variant="quiet"
          icon="logout"
          icon-only
          :label="t('platform.signOut')"
          :loading="platform.pending.logout"
          @click="signOut"
        />
      </span>
    </header>
    <main class="platform-layout__main">
      <router-view />
    </main>
  </div>
</template>

<style scoped>
.platform-layout { display: flex; flex-direction: column; min-height: 100vh; background: var(--ground); color: var(--ink); }
.platform-layout__header { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); min-height: var(--touch-lg); padding: 0 var(--space-4); border-bottom: 1px solid var(--line); background: var(--surface); }
.platform-layout__title { font-size: var(--text-xl); font-weight: 600; }
.platform-layout__user { display: inline-flex; align-items: center; gap: var(--space-2); min-width: 0; }
.platform-layout__name { font-size: var(--text-md); color: var(--ink-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.platform-layout__user :deep(.app-button--icon) { width: var(--touch); height: var(--touch); }
.platform-layout__main { display: flex; flex-direction: column; flex: 1; }
</style>
