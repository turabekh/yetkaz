<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../base/AppButton.vue'
import OrderChatPanel from './OrderChatPanel.vue'
import { chatRoles, hasAnyRole } from '../../core/auth/access'
import { useSessionStore } from '../../core/stores/session'
import { useStaffChatUnreadStore } from '../../core/stores/staffChatUnread'

const props = withDefaults(defineProps<{ orderId: string; orderNumber: number; customerName?: string | null | undefined; block?: boolean; label?: string; iconOnly?: boolean }>(), { customerName: null, block: false, label: '', iconOnly: false })

const { t } = useI18n()
const session = useSessionStore()
const unread = useStaffChatUnreadStore()
const open = ref(false)
const allowed = computed(() => hasAnyRole(session.roles ?? null, chatRoles))
const count = computed(() => unread.unreadFor(props.orderId))
let stop: (() => void) | null = null

onMounted(() => {
  if (allowed.value) stop = unread.start()
})
onBeforeUnmount(() => {
  stop?.()
  stop = null
})
</script>

<template>
  <span v-if="allowed" class="chat-entry" :class="{ 'chat-entry--block': block }" data-test="staff-chat-entry">
    <AppButton variant="secondary" :size="iconOnly ? 'md' : 'lg'" icon="o_chat" :block="block" :icon-only="iconOnly" :label="label || t('staffChat.open')" data-test="staff-chat-open" @click="open = true" />
    <span v-if="count > 0" class="chat-entry__badge" :aria-label="t('staffChat.unread', { n: count })" data-test="staff-chat-unread">{{ count }}</span>
    <OrderChatPanel v-if="open" :order-id="orderId" :order-number="orderNumber" :customer-name="customerName" @close="open = false" />
  </span>
</template>

<style scoped>
.chat-entry { position: relative; display: inline-flex; max-width: 100%; }
.chat-entry--block { display: flex; }
.chat-entry--block > :deep(.app-button) { flex: 1; }
.chat-entry__badge { position: absolute; top: calc(var(--space-2) * -1); right: calc(var(--space-2) * -1); display: inline-flex; align-items: center; justify-content: center; min-width: 24px; height: 24px; padding: 0 var(--space-1); border-radius: var(--radius-pill); background: var(--attention); color: var(--ink); font-size: var(--text-xs); font-weight: 800; pointer-events: none; }
.chat-entry--block .chat-entry__badge { right: var(--space-2); }
</style>
