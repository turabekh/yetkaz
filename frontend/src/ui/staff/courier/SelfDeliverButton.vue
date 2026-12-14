<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { courierRoles, hasAnyRole } from '../../../core/auth/access'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useCourierStore } from '../../../core/stores/courier'
import { useSessionStore } from '../../../core/stores/session'
import AppButton from '../../base/AppButton.vue'

const props = withDefaults(defineProps<{ orderId: string; disabled?: boolean }>(), { disabled: false })
const { t } = useI18n()
const router = useRouter()
const store = useCourierStore()
const session = useSessionStore()
const allowed = computed(() => hasAnyRole(session.roles ?? null, courierRoles))
const error = computed(() => (store.takeErrorId === props.orderId && store.takeErrorCode ? translateErrorCode(t, store.takeErrorCode) : ''))

async function take() {
  if (await store.take(props.orderId)) await router.push({ name: 'staff-courier' })
}
</script>

<template>
  <div v-if="allowed" class="self-deliver" data-test="self-deliver">
    <AppButton
      type="button"
      size="lg"
      block
      icon="o_directions_walk"
      :label="t('selfDelivery.action')"
      :disabled="disabled || store.takePendingId !== null"
      :loading="store.takePendingId === orderId"
      data-test="self-deliver-action"
      @click="take()"
    />
    <p class="self-deliver__hint">{{ t('selfDelivery.hint') }}</p>
    <p v-if="error" class="self-deliver__error" role="alert" data-test="self-deliver-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ error }}</span>
    </p>
  </div>
</template>

<style scoped>
.self-deliver { display: flex; flex-direction: column; gap: var(--space-1); }
.self-deliver__hint { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.self-deliver__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); }
</style>
