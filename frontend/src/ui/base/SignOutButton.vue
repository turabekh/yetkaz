<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from './AppButton.vue'
import { useSessionStore } from '../../core/stores/session'
import { loginPath } from '../../core/auth/access'

const props = withDefaults(defineProps<{ next?: string | null; block?: boolean; compact?: boolean }>(), { next: null, block: false, compact: false })
const { t } = useI18n()
const session = useSessionStore()
const router = useRouter()

async function signOut() {
  await session.logout()
  await router.replace(props.next ? { path: loginPath, query: { next: props.next } } : { path: loginPath })
}
</script>

<template>
  <AppButton
    data-test="sign-out"
    variant="secondary"
    icon="logout"
    :block="block"
    :icon-only="compact"
    :label="t('auth.signOut')"
    :loading="session.pending"
    @click="signOut"
  />
</template>
