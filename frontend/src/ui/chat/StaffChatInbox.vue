<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../base/AppButton.vue'
import EmptyState from '../base/EmptyState.vue'
import OrderChatPanel from './OrderChatPanel.vue'
import type { ChatUnreadOrder } from '../../core/api/orderChat'
import { chatRoles, hasAnyRole } from '../../core/auth/access'
import { formatChatTime } from '../../core/domain/orderChat'
import { useSessionStore } from '../../core/stores/session'
import { useStaffChatUnreadStore } from '../../core/stores/staffChatUnread'

const { t, locale } = useI18n()
const session = useSessionStore()
const unread = useStaffChatUnreadStore()
const listOpen = ref(false)
const chat = ref<ChatUnreadOrder | null>(null)
const allowed = computed(() => hasAnyRole(session.roles ?? null, chatRoles))
let stop: (() => void) | null = null

function watchUnread(on: boolean) {
  stop?.()
  stop = null
  if (on) stop = unread.start()
  else listOpen.value = false
}

function toggleList() {
  listOpen.value = !listOpen.value
  if (listOpen.value) void unread.refresh()
}

function openChat(row: ChatUnreadOrder) {
  listOpen.value = false
  chat.value = row
}

onMounted(() => watchUnread(allowed.value))
watch(allowed, (on) => watchUnread(on))
onBeforeUnmount(() => watchUnread(false))
</script>

<template>
  <div v-if="allowed" class="chat-inbox" data-test="staff-chat-inbox">
    <button
      type="button"
      class="chat-inbox__toggle"
      :aria-label="unread.total > 0 ? t('staffChat.inboxBadge', { n: unread.total }) : t('staffChat.inbox')"
      :title="t('staffChat.inbox')"
      :aria-expanded="listOpen ? 'true' : 'false'"
      data-test="staff-chat-toggle"
      @click="toggleList()"
    >
      <q-icon name="o_chat" size="24px" />
      <span v-if="unread.total > 0" class="chat-inbox__badge" data-test="staff-chat-total">{{ unread.total }}</span>
    </button>
    <template v-if="listOpen">
      <div class="chat-inbox__backdrop" data-test="staff-chat-list-backdrop" @click="listOpen = false" />
      <section class="chat-inbox__list" :aria-label="t('staffChat.inbox')" data-test="staff-chat-list" @keydown.esc="listOpen = false">
        <h2 class="chat-inbox__h2">{{ t('staffChat.inbox') }}</h2>
        <p v-if="unread.state === 'idle'" class="chat-inbox__status" role="status" data-test="staff-chat-list-loading">
          <q-spinner size="20px" />
          <span>{{ t('chat.loading') }}</span>
        </p>
        <div v-else-if="unread.state === 'error'" class="chat-inbox__status chat-inbox__status--error" role="alert" data-test="staff-chat-list-error">
          <q-icon name="o_error" size="20px" />
          <span>{{ t('staffChat.loadError') }}</span>
          <AppButton variant="secondary" :label="t('staffChat.retry')" @click="unread.refresh()" />
        </div>
        <EmptyState v-else-if="unread.orders.length === 0" icon="o_chat" :text="t('staffChat.empty')" data-test="staff-chat-list-empty" />
        <ul v-else class="chat-inbox__rows">
          <li v-for="row in unread.orders" :key="row.order_id">
            <button type="button" class="chat-inbox__row" data-test="staff-chat-row" @click="openChat(row)">
              <span class="chat-inbox__top">
                <strong class="chat-inbox__number">{{ t('staffChat.orderNumber', { number: row.order_number }) }}</strong>
                <span class="chat-inbox__time" data-test="staff-chat-row-time">{{ formatChatTime(row.last_at, locale) }}</span>
              </span>
              <span class="chat-inbox__name" data-test="staff-chat-row-name">{{ row.customer_name ?? t('staffChat.customerUnknown') }}</span>
              <span class="chat-inbox__bottom">
                <span class="chat-inbox__text" data-test="staff-chat-row-text"><q-icon v-if="row.last_text === null" name="o_mic" size="16px" />{{ row.last_text ?? t('staffChat.voice') }}</span>
                <span class="chat-inbox__count" :aria-label="t('staffChat.unread', { n: row.unread })" data-test="staff-chat-row-unread">{{ row.unread }}</span>
              </span>
            </button>
          </li>
        </ul>
      </section>
    </template>
    <OrderChatPanel v-if="chat" :order-id="chat.order_id" :order-number="chat.order_number" :customer-name="chat.customer_name" @close="chat = null" />
  </div>
</template>

<style scoped>
.chat-inbox { display: inline-flex; flex: 0 0 auto; }
.chat-inbox__toggle { position: relative; display: inline-flex; align-items: center; justify-content: center; min-width: var(--touch); min-height: var(--touch); padding: 0; border: 0; border-radius: var(--radius-pill); background: transparent; color: var(--ink-inverse); cursor: pointer; }
.chat-inbox__toggle:focus-visible { outline: 2px solid var(--ink-inverse); outline-offset: 2px; }
.chat-inbox__badge { position: absolute; top: 2px; right: 0; display: inline-flex; align-items: center; justify-content: center; min-width: 20px; height: 20px; padding: 0 var(--space-1); border-radius: var(--radius-pill); background: var(--attention); color: var(--ink); font-size: var(--text-xs); font-weight: 800; }
.chat-inbox__backdrop { position: fixed; inset: 0; z-index: 3000; background: color-mix(in srgb, var(--ink) 40%, transparent); }
.chat-inbox__list { position: fixed; top: 56px; right: var(--space-2); z-index: 3001; display: flex; flex-direction: column; width: min(380px, calc(100vw - var(--space-4))); max-height: calc(100dvh - 72px); overflow-y: auto; overscroll-behavior: contain; border-radius: var(--radius-lg); background: var(--surface); color: var(--ink); box-shadow: var(--shadow-2); }
.chat-inbox__h2 { margin: 0; padding: var(--space-3) var(--space-4); border-bottom: 1px solid var(--line); font-size: var(--text-lg); font-weight: 700; }
.chat-inbox__status { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; padding: var(--space-4); }
.chat-inbox__status--error { color: var(--danger); }
.chat-inbox__rows { margin: 0; padding: 0; list-style: none; }
.chat-inbox__row { display: flex; flex-direction: column; gap: 2px; width: 100%; min-height: var(--touch-lg); padding: var(--space-3) var(--space-4); border: 0; border-bottom: 1px solid var(--line); background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; }
.chat-inbox__row:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
.chat-inbox__top, .chat-inbox__bottom { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); }
.chat-inbox__number { font-size: var(--text-md); }
.chat-inbox__time { flex: none; font-size: var(--text-xs); color: var(--ink-2); font-variant-numeric: tabular-nums; }
.chat-inbox__name { font-size: var(--text-sm); color: var(--ink-2); }
.chat-inbox__text { display: inline-flex; align-items: center; gap: var(--space-1); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.chat-inbox__count { display: inline-flex; flex: none; align-items: center; justify-content: center; min-width: 24px; height: 24px; padding: 0 var(--space-1); border-radius: var(--radius-pill); background: var(--primary); color: var(--ink-inverse); font-size: var(--text-xs); font-weight: 800; }
</style>
