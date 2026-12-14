<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { courierRoles, hasAnyRole, operationsRoles, sellRoles, pickRoles } from '../../core/auth/access'
import { startVisiblePolling } from '../../core/polling'
import { useOutgoingOrdersStore } from '../../core/stores/outgoingOrders'
import { usePickQueueStore } from '../../core/stores/picking'
import { useSessionStore } from '../../core/stores/session'

const { t } = useI18n()
const session = useSessionStore()
const queue = usePickQueueStore()
const outgoing = useOutgoingOrdersStore()
const refreshMs = 30000
let stopPolling: (() => void) | null = null
const canPick = computed(() => hasAnyRole(session.roles, pickRoles))
const toSendCount = computed(() => (canPick.value ? outgoing.toSend.length : 0))
const workCount = computed(() => (canPick.value ? queue.items.length + outgoing.toSend.length : 0))
const tiles = computed(() =>
  [
    { to: '/staff/quick-sell', icon: 'point_of_sale', label: t('staffHome.quickSell'), test: 'tile-quick-sell', roles: sellRoles, badge: 0 },
    { to: '/staff/pos', icon: 'storefront', label: t('staffHome.pos'), test: 'tile-pos', roles: sellRoles, badge: 0 },
    { to: '/staff/sales', icon: 'receipt_long', label: t('staffHome.sales'), test: 'tile-sales', roles: sellRoles, badge: 0 },
    { to: '/staff/picking', icon: 'checklist', label: t('staffHome.picking'), test: 'tile-picking', roles: pickRoles, badge: workCount.value },
    { to: '/staff/courier', icon: 'local_shipping', label: t('staffHome.courier'), test: 'tile-courier', roles: courierRoles, badge: 0 },
    { to: '/staff/operations', icon: 'view_kanban', label: t('staffHome.operations'), test: 'tile-operations', roles: operationsRoles, badge: 0 }
  ].filter((tile) => hasAnyRole(session.roles, tile.roles))
)

function refresh() {
  if (!canPick.value) return
  void queue.refresh(session.me?.id ?? null)
  void outgoing.refresh()
}

onMounted(() => {
  if (!canPick.value) return
  refresh()
  stopPolling = startVisiblePolling(refresh, refreshMs)
})
onBeforeUnmount(() => {
  if (stopPolling) stopPolling()
})
</script>

<template>
  <q-page class="staff-home">
    <h1 class="staff-home__title">{{ t('staff.title') }}</h1>
    <router-link v-if="toSendCount > 0" to="/staff/picking" class="staff-home__banner" data-test="staff-home-send-banner">
      <q-icon name="o_local_shipping" size="24px" />
      <span class="staff-home__banner-text">{{ t('staffOrders.homeBanner', { n: toSendCount }, toSendCount) }}</span>
      <q-icon name="o_chevron_right" size="24px" />
    </router-link>
    <nav v-if="tiles.length" class="staff-home__tiles" :aria-label="t('staffHome.label')">
      <router-link v-for="tile in tiles" :key="tile.to" :to="tile.to" class="staff-home__tile" :data-test="tile.test">
        <q-icon :name="tile.icon" size="32px" />
        <span>{{ tile.label }}</span>
        <span v-if="tile.badge > 0" class="staff-home__badge" :aria-label="t('staffOrders.tileBadge', { n: tile.badge }, tile.badge)" data-test="tile-badge">{{ tile.badge }}</span>
      </router-link>
    </nav>
    <p v-else class="staff-home__text" data-test="staff-home-empty">{{ t('staffHome.empty') }}</p>
  </q-page>
</template>

<style scoped>
.staff-home { padding: var(--space-4); }
.staff-home__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0 0 var(--space-4); }
.staff-home__text { color: var(--ink-2); margin: 0; }
.staff-home__banner {
  display: flex; align-items: center; gap: var(--space-3); min-height: var(--touch-lg); margin: 0 0 var(--space-4);
  padding: var(--space-3) var(--space-4); border: 2px solid var(--attention); border-radius: var(--radius-md);
  background: var(--attention-tint); color: var(--attention); text-decoration: none; font-size: var(--text-md); font-weight: 700;
}
.staff-home__banner-text { flex: 1 1 auto; }
.staff-home__tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: var(--space-3); }
.staff-home__tile {
  position: relative; display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); min-height: 96px;
  padding: var(--space-4); border-radius: var(--radius-md); background: var(--surface); color: var(--ink);
  border: 1px solid var(--line); text-decoration: none; font-size: var(--text-lg); font-weight: 600;
}
.staff-home__badge {
  position: absolute; top: var(--space-2); right: var(--space-2); display: inline-flex; align-items: center; justify-content: center;
  min-width: 28px; height: 28px; padding: 0 var(--space-2); border-radius: var(--radius-pill);
  background: var(--attention); color: var(--ink-inverse); font-size: var(--text-sm); font-weight: 700;
}
</style>
