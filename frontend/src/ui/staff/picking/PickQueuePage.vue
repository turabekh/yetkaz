<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { usePickQueueStore } from '../../../core/stores/picking'
import { useSessionStore } from '../../../core/stores/session'
import { minutesSince } from '../../../core/domain/picking'
import { translateErrorCode } from '../../../core/i18n/errors'
import AppButton from '../../base/AppButton.vue'

const { t } = useI18n()
const router = useRouter()
const store = usePickQueueStore()
const session = useSessionStore()
const myId = computed(() => session.me?.id ?? null)
const now = ref(Date.now())
const refreshMs = 30000
let timer: ReturnType<typeof setInterval> | null = null

function tick() {
  now.value = Date.now()
  if (globalThis.document?.visibilityState !== 'hidden') void store.refresh(myId.value)
}

async function take(id: string) {
  const list = await store.claim(id)
  if (list) await router.push(`/staff/picking/${list.id}`)
}

onMounted(() => {
  void store.load(myId.value)
  timer = setInterval(tick, refreshMs)
})
onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <q-page class="pick-queue">
    <h1 class="pick-queue__title">{{ t('picking.queueTitle') }}</h1>
    <p v-if="store.errorCode" class="pick-queue__error" role="alert" data-test="pick-queue-error">{{ translateErrorCode(t, store.errorCode) }}</p>
    <p v-if="store.state === 'loading'" data-test="pick-queue-loading">{{ t('picking.loading') }}</p>
    <div v-else-if="store.state === 'error'" data-test="pick-queue-load-error">
      <p>{{ t('picking.loadError') }}</p>
      <AppButton variant="secondary" :label="t('picking.retry')" @click="store.load(myId)" />
    </div>
    <p v-else-if="store.items.length === 0" data-test="pick-queue-empty">{{ t('picking.empty') }}</p>
    <ul v-else class="pick-queue__list">
      <li v-for="item in store.items" :key="item.id" class="pick-queue__row" data-test="pick-queue-row">
        <div class="pick-queue__main">
          <span class="pick-queue__number">{{ t('picking.orderNumber', { number: item.number }) }}</span>
          <span class="pick-queue__meta">{{ t('picking.minutesAgo', { n: minutesSince(item.placed_at, now) }) }}</span>
          <span class="pick-queue__meta">{{ t('picking.itemCount', { done: item.picked_count, total: item.item_count }) }}</span>
          <span v-if="item.picker && item.picker.id === myId" class="pick-queue__mine" data-test="pick-queue-mine">{{ t('picking.mine') }}</span>
          <span v-else-if="item.picker" class="pick-queue__meta">{{ item.picker.name ? t('picking.takenBy', { name: item.picker.name }) : t('picking.takenBySomeone') }}</span>
          <span v-if="item.status === 'awaiting_customer'" class="pick-queue__await" data-test="pick-queue-awaiting"><q-icon name="hourglass_empty" size="16px" />{{ t('picking.awaitingBadge') }}</span>
        </div>
        <AppButton
          :label="item.picker && item.picker.id === myId ? t('picking.open') : t('picking.claim')"
          :loading="store.claimingId === item.id"
          :disabled="store.claimingId !== null"
          :data-test="`pick-claim-${item.id}`"
          @click="take(item.id)"
        />
      </li>
    </ul>
  </q-page>
</template>

<style scoped>
.pick-queue { padding: var(--space-4); }
.pick-queue__title { font-size: var(--text-2xl); margin: 0 0 var(--space-4); }
.pick-queue__error { color: var(--danger); }
.pick-queue__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.pick-queue__row { display: flex; align-items: center; gap: var(--space-3); min-height: 64px; padding: var(--space-2) var(--space-3); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); }
.pick-queue__main { flex: 1 1 auto; display: flex; flex-direction: column; }
.pick-queue__number { font-size: var(--text-lg); font-weight: 700; }
.pick-queue__meta { color: var(--ink-2); font-size: var(--text-sm); }
.pick-queue__mine { font-weight: 700; color: var(--primary); }
.pick-queue__await { display: flex; align-items: center; gap: var(--space-1); font-size: var(--text-sm); font-weight: 700; color: var(--attention); }
</style>
