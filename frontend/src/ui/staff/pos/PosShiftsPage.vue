<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { formatAuditTime } from '../../../core/domain/audit'
import { usePosDocsStore } from '../../../core/stores/posDocs'
import { useSessionStore } from '../../../core/stores/session'

const { t, locale } = useI18n()
const docs = usePosDocsStore()
const session = useSessionStore()
const day = ref('')
const cashierId = ref('')
const known = ref<{ id: string; name: string }[]>([])
const canFilter = computed(() => (session.roles ?? []).some((role) => role === 'admin' || role === 'owner'))

async function load() {
  await docs.loadShifts({ day: day.value || undefined, cashierId: canFilter.value && cashierId.value ? cashierId.value : undefined })
  if (docs.shiftsState !== 'ready') return
  for (const item of docs.shifts) {
    if (!known.value.some((entry) => entry.id === item.shift.cashier_id)) {
      known.value.push({ id: item.shift.cashier_id, name: item.cashier_username ?? t('posDocs.unknownCashier') })
    }
  }
}
function onDay() {
  known.value = []
  cashierId.value = ''
  void load()
}
onMounted(() => {
  void load()
})
</script>

<template>
  <q-page class="pos-shifts">
    <h1 class="pos-shifts__title">{{ t('posDocs.shiftsTitle') }}</h1>
    <div class="pos-shifts__filters">
      <label class="pos-shifts__field">
        <span>{{ t('posDocs.day') }}</span>
        <input v-model="day" type="date" class="pos-shifts__input" data-test="shifts-day" @change="onDay">
      </label>
      <label v-if="canFilter" class="pos-shifts__field">
        <span>{{ t('posDocs.cashierFilter') }}</span>
        <select v-model="cashierId" class="pos-shifts__input" data-test="shifts-cashier" @change="load">
          <option value="">{{ t('posDocs.allCashiers') }}</option>
          <option v-for="entry in known" :key="entry.id" :value="entry.id">{{ entry.name }}</option>
        </select>
      </label>
    </div>

    <p v-if="docs.shiftsState === 'loading'" class="pos-shifts__hint" data-test="shifts-loading">{{ t('posDocs.loading') }}</p>
    <div v-else-if="docs.shiftsState === 'error'">
      <p class="pos-shifts__error" role="alert" data-test="shifts-error">{{ t('posDocs.loadError') }}</p>
      <AppButton :label="t('posDocs.retry')" variant="secondary" icon="refresh" @click="load" />
    </div>
    <p v-else-if="docs.shifts.length === 0" class="pos-shifts__hint" data-test="shifts-empty">{{ t('posDocs.shiftsEmpty') }}</p>
    <ul v-else class="pos-shifts__list">
      <li v-for="item in docs.shifts" :key="item.shift.id">
        <router-link :to="{ name: 'staff-pos-shift-report', params: { id: item.shift.id } }" class="pos-shifts__row" data-test="shift-row">
          <span class="pos-shifts__who">
            {{ t('posDocs.shiftRow', { cashier: item.cashier_username ?? t('posDocs.unknownCashier'), time: formatAuditTime(item.shift.opened_at, locale) }) }}
          </span>
          <span class="pos-shifts__status" :data-test="`shift-status-${item.shift.status}`">
            <q-icon :name="item.shift.status === 'open' ? 'lock_open' : 'lock'" size="18px" />
            {{ t(item.shift.status === 'open' ? 'posDocs.shiftOpen' : 'posDocs.shiftClosed') }}
          </span>
          <MoneyText :amount="item.expected_cash" size="sm" />
        </router-link>
      </li>
    </ul>

    <router-link :to="{ name: 'staff-pos' }" class="pos-shifts__link" data-test="back-to-till">{{ t('pos.backToTill') }}</router-link>
  </q-page>
</template>

<style scoped>
.pos-shifts { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.pos-shifts__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.pos-shifts__hint { color: var(--ink-2); margin: 0; }
.pos-shifts__error { color: var(--danger); margin: 0; }
.pos-shifts__filters { display: flex; gap: var(--space-3); flex-wrap: wrap; }
.pos-shifts__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--ink-2); }
.pos-shifts__input {
  min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-sm);
  font: inherit; font-size: var(--text-md); color: var(--ink); background: var(--surface);
}
.pos-shifts__list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-2); }
.pos-shifts__row {
  min-height: var(--touch); display: grid; grid-template-columns: 1fr auto; gap: var(--space-1) var(--space-3); padding: var(--space-3);
  border: 1px solid var(--line); border-radius: var(--radius-sm); color: var(--ink); text-decoration: none;
}
.pos-shifts__who { font-weight: 600; }
.pos-shifts__status { display: inline-flex; align-items: center; gap: var(--space-1); color: var(--ink-2); font-size: var(--text-sm); }
.pos-shifts__link { min-height: var(--touch); display: inline-flex; align-items: center; color: var(--primary); font-weight: 600; }
</style>
