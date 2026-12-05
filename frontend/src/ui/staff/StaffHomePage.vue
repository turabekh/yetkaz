<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { courierRoles, hasAnyRole, operationsRoles, sellRoles, pickRoles } from '../../core/auth/access'
import { useSessionStore } from '../../core/stores/session'

const { t } = useI18n()
const session = useSessionStore()
const tiles = computed(() =>
  [
    { to: '/staff/quick-sell', icon: 'point_of_sale', label: t('staffHome.quickSell'), test: 'tile-quick-sell', roles: sellRoles },
    { to: '/staff/pos', icon: 'storefront', label: t('staffHome.pos'), test: 'tile-pos', roles: sellRoles },
    { to: '/staff/sales', icon: 'receipt_long', label: t('staffHome.sales'), test: 'tile-sales', roles: sellRoles },
    { to: '/staff/picking', icon: 'checklist', label: t('staffHome.picking'), test: 'tile-picking', roles: pickRoles },
    { to: '/staff/courier', icon: 'local_shipping', label: t('staffHome.courier'), test: 'tile-courier', roles: courierRoles },
    { to: '/staff/operations', icon: 'view_kanban', label: t('staffHome.operations'), test: 'tile-operations', roles: operationsRoles }
  ].filter((tile) => hasAnyRole(session.roles, tile.roles))
)
</script>

<template>
  <q-page class="staff-home">
    <h1 class="staff-home__title">{{ t('staff.title') }}</h1>
    <nav v-if="tiles.length" class="staff-home__tiles" :aria-label="t('staffHome.label')">
      <router-link v-for="tile in tiles" :key="tile.to" :to="tile.to" class="staff-home__tile" :data-test="tile.test">
        <q-icon :name="tile.icon" size="32px" />
        <span>{{ tile.label }}</span>
      </router-link>
    </nav>
    <p v-else class="staff-home__text" data-test="staff-home-empty">{{ t('staffHome.empty') }}</p>
  </q-page>
</template>

<style scoped>
.staff-home { padding: var(--space-4); }
.staff-home__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0 0 var(--space-4); }
.staff-home__text { color: var(--ink-2); margin: 0; }
.staff-home__tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); gap: var(--space-3); }
.staff-home__tile {
  display: flex; flex-direction: column; align-items: flex-start; gap: var(--space-2); min-height: 96px;
  padding: var(--space-4); border-radius: var(--radius-md); background: var(--surface); color: var(--ink);
  border: 1px solid var(--line); text-decoration: none; font-size: var(--text-lg); font-weight: 600;
}
</style>
