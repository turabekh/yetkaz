<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { clockTickMs, startPolling } from '../../../core/domain/operations'
import { useAdminOrderStore } from '../../../core/stores/adminOrders'
import { useOperationsStore } from '../../../core/stores/operations'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import OperationsCard from './OperationsCard.vue'
import OperationsDrawer from './OperationsDrawer.vue'

const { t } = useI18n()
const store = useOperationsStore()
const openId = ref<string | null>(null)
const adminOrder = useAdminOrderStore()
const columns = computed(() => store.columns)
const title = ref<HTMLElement | null>(null)
const openCard = computed(() => columns.value.flatMap((column) => column.cards).find((card) => card.id === openId.value) ?? null)
const openNumber = ref(0)
let stop: (() => void) | null = null
let clock: ReturnType<typeof setInterval> | null = null

function focusTarget(previous: HTMLElement | null): HTMLElement | null {
  const wide = typeof window.matchMedia === 'function' && window.matchMedia('(min-width: 1024px)').matches
  if (previous?.isConnected && previous !== document.body) {
    const column = previous.closest('.ops__column')
    if (!column || wide || column.classList.contains('ops__column--selected')) return previous
  }
  const status = openCard.value?.status
  if (status && (wide || store.selected === status)) return document.querySelector<HTMLElement>(`[data-test="column-head-${status}"]`) ?? title.value
  return title.value
}

watch(() => store.board?.version, (version, previous) => {
  if (openId.value && previous !== undefined && version !== previous) void adminOrder.refresh()
})

function open(id: string) {
  openId.value = id
  openNumber.value = columns.value.flatMap((column) => column.cards).find((card) => card.id === id)?.number ?? 0
}

function close() {
  openId.value = null
  void store.load()
}

onMounted(() => {
  void store.load()
  stop = startPolling(() => store.checkVersion())
  clock = setInterval(() => store.tick(), clockTickMs)
})

onBeforeUnmount(() => {
  stop?.()
  stop = null
  if (clock !== null) clearInterval(clock)
  clock = null
})
</script>

<template>
  <q-page class="ops">
    <h1 ref="title" class="ops__title" tabindex="-1" data-test="ops-title">{{ t('operations.title') }}</h1>
    <p v-if="store.board" class="ops__muted" data-test="ops-summary">{{ t('operations.summary', { delivered: store.board.summary.delivered_today, cancelled: store.board.summary.cancelled_today }) }}</p>

    <p v-if="store.state === 'loading' || store.state === 'idle'" class="ops__muted" data-test="ops-loading">
      <q-spinner size="20px" />
      <span>{{ t('operations.loading') }}</span>
    </p>
    <div v-else-if="store.state === 'error'" class="ops__error" role="alert" data-test="ops-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ t('operations.loadError') }}</span>
      <AppButton variant="secondary" type="button" :label="t('operations.retry')" data-test="ops-retry" @click="store.load()" />
    </div>
    <template v-else>
      <p v-if="store.refreshFailed" class="ops__error" role="status" data-test="ops-refresh-error">
        <q-icon name="o_sync_problem" size="20px" />
        <span>{{ t('operations.refreshError') }}</span>
      </p>
      <nav class="ops__chips" :aria-label="t('operations.columns')">
        <button
          v-for="column in columns"
          :key="column.status"
          type="button"
          class="ops__chip"
          :class="{ 'ops__chip--active': store.selected === column.status }"
          :aria-pressed="store.selected === column.status"
          :data-test="`chip-${column.status}`"
          @click="store.select(column.status)"
        >
          {{ t('operations.chip', { label: t(`operations.status.${column.status}`), n: column.count }) }}
        </button>
      </nav>
      <div class="ops__grid">
        <section
          v-for="column in columns"
          :key="column.status"
          class="ops__column"
          :class="{ 'ops__column--selected': store.selected === column.status }"
          :aria-label="t(`operations.status.${column.status}`)"
          :data-test="`column-${column.status}`"
        >
          <h2 class="ops__column-head" tabindex="-1" :data-test="`column-head-${column.status}`">
            <span>{{ t(`operations.status.${column.status}`) }}</span>
            <span class="ops__count" data-test="column-count">{{ t('operations.count', { n: column.count }) }}</span>
          </h2>
          <EmptyState v-if="column.cards.length === 0" :text="t('operations.empty')" data-test="column-empty" />
          <OperationsCard v-for="card in column.cards" :key="card.id" :card="card" :fresh="store.freshIds.includes(card.id)" :drawer-open="openId !== null" @open="open" @changed="store.load()" />
        </section>
      </div>
    </template>

    <OperationsDrawer v-if="openId" :order-id="openId" :title="t('operations.drawerTitle', { number: openCard?.number ?? openNumber })" :focus-target="focusTarget" @close="close()" />
  </q-page>
</template>

<style scoped>
.ops { padding: var(--space-3); display: flex; flex-direction: column; gap: var(--space-3); }
.ops__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.ops__muted, .ops__error { display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap; margin: 0; }
.ops__muted { color: var(--ink-2); font-size: var(--text-sm); }
.ops__error { color: var(--danger); }
.ops__error[role='status'] { flex-wrap: nowrap; align-items: flex-start; font-size: var(--text-sm); line-height: 20px; }
.ops__error[role='status'] .q-icon { flex: none; }
.ops__chips { display: flex; gap: var(--space-2); overflow-x: auto; padding-bottom: var(--space-1); }
.ops__chip { flex: none; min-height: var(--touch); padding: 0 var(--space-3); border-radius: var(--radius-pill); border: 1px solid var(--line); background: var(--surface); color: var(--ink); font: inherit; font-size: var(--text-sm); }
.ops__chip--active { background: var(--primary-tint); color: var(--primary); border-color: var(--primary); font-weight: 700; }
.ops__grid { display: block; }
.ops__column { display: none; flex-direction: column; gap: var(--space-2); }
.ops__column--selected { display: flex; }
.ops__column-head { display: flex; justify-content: space-between; align-items: center; font-size: var(--text-md); margin: 0; }
.ops__count { color: var(--ink-2); font-size: var(--text-sm); }
@media (min-width: 1024px) {
  .ops__chips { display: none; }
  .ops__grid { display: grid; grid-template-columns: repeat(6, minmax(220px, 1fr)); gap: var(--space-3); overflow-x: auto; align-items: start; }
  .ops__column { display: flex; }
}
</style>
