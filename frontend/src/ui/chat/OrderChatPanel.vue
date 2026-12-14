<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import ChatThread from './ChatThread.vue'
import { useStaffChatUnreadStore } from '../../core/stores/staffChatUnread'

const props = defineProps<{ orderId: string; orderNumber: number; customerName?: string | null | undefined; draft?: string | undefined }>()
const emit = defineEmits<{ close: [] }>()

const { t } = useI18n()
const unread = useStaffChatUnreadStore()
const title = computed(() => (props.customerName ? t('staffChat.title', { number: props.orderNumber, name: props.customerName }) : t('staffChat.titleNoName', { number: props.orderNumber })))

function onKey(event: KeyboardEvent) {
  if (event.key === 'Escape') emit('close')
}

onMounted(() => document.addEventListener('keydown', onKey))
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey)
  void unread.refresh()
})
</script>

<template>
  <Teleport to="body">
    <div class="chat-panel" data-test="staff-chat-panel">
      <div class="chat-panel__backdrop" data-test="staff-chat-backdrop" @click="emit('close')" />
      <section class="chat-panel__sheet" role="dialog" aria-modal="true" :aria-label="title">
        <header class="chat-panel__head">
          <h2 class="chat-panel__title" data-test="staff-chat-title">{{ title }}</h2>
          <button type="button" class="chat-panel__close" :aria-label="t('staffChat.close')" data-test="staff-chat-close" @click="emit('close')">
            <q-icon name="o_close" size="24px" />
          </button>
        </header>
        <ChatThread :order-id="orderId" side="staff" :initial-draft="draft" />
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.chat-panel { position: fixed; inset: 0; z-index: 6000; display: flex; align-items: flex-end; justify-content: center; }
.chat-panel__backdrop { position: absolute; inset: 0; background: color-mix(in srgb, var(--ink) 40%, transparent); }
.chat-panel__sheet { position: relative; display: flex; flex-direction: column; width: 100%; height: min(92dvh, 720px); min-height: 0; overflow: hidden; border-radius: var(--radius-lg) var(--radius-lg) 0 0; background: var(--surface); color: var(--ink); box-shadow: var(--shadow-2); }
.chat-panel__head { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch-lg); padding: 0 var(--space-2) 0 var(--space-4); border-bottom: 1px solid var(--line); }
.chat-panel__title { flex: 1; min-width: 0; margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--text-lg); font-weight: 700; }
.chat-panel__close { display: inline-flex; flex: none; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); padding: 0; border: 0; border-radius: var(--radius-pill); background: transparent; color: var(--ink); cursor: pointer; }
.chat-panel__close:focus-visible { outline: 2px solid var(--primary); }
@media (min-width: 600px) {
  .chat-panel { align-items: stretch; justify-content: flex-end; }
  .chat-panel__sheet { width: 420px; height: auto; border-radius: 0; }
}
</style>
