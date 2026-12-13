<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useNewOrderAlerts } from './useNewOrderAlerts'

const { t } = useI18n()
const { active, count, link, soundOn, enabling, toggleSound } = useNewOrderAlerts()
</script>

<template>
  <div v-if="active" class="order-alerts" data-test="order-alerts">
    <router-link
      v-if="count > 0 && link"
      :to="link"
      class="order-alerts__badge"
      :aria-label="t('staffAlerts.badge', { n: count })"
      :title="t('staffAlerts.badge', { n: count })"
      data-test="order-alerts-badge"
    >
      <q-icon class="order-alerts__badge-icon" name="o_receipt_long" size="20px" />
      <span data-test="order-alerts-count">{{ count }}</span>
    </router-link>
    <button
      type="button"
      class="order-alerts__bell"
      :class="{ 'order-alerts__bell--on': soundOn }"
      :aria-label="soundOn ? t('staffAlerts.turnOff') : t('staffAlerts.enable')"
      :title="soundOn ? t('staffAlerts.turnOff') : t('staffAlerts.enable')"
      :aria-pressed="soundOn ? 'true' : 'false'"
      :disabled="enabling"
      data-test="order-alerts-bell"
      @click="toggleSound()"
    >
      <q-icon :name="soundOn ? 'o_notifications_active' : 'o_notifications_off'" size="24px" />
    </button>
  </div>
</template>

<style scoped>
.order-alerts { display: inline-flex; align-items: center; gap: var(--space-1); flex: 0 0 auto; }
.order-alerts__badge { display: inline-flex; align-items: center; gap: var(--space-1); min-height: var(--touch); min-width: var(--touch); justify-content: center; padding: 0 var(--space-2); border-radius: var(--radius-pill); background: var(--ink-inverse); color: var(--primary); font-size: var(--text-sm); font-weight: 800; text-decoration: none; }
.order-alerts__badge:focus-visible, .order-alerts__bell:focus-visible { outline: 2px solid var(--ink-inverse); outline-offset: 2px; }
.order-alerts__bell { display: inline-flex; align-items: center; justify-content: center; min-width: var(--touch); min-height: var(--touch); border: 0; border-radius: var(--radius-pill); background: transparent; color: var(--ink-inverse); cursor: pointer; }
.order-alerts__bell--on { background: var(--primary-tint); color: var(--primary); }
@media (max-width: 479px) {
  .order-alerts { gap: 0; }
  .order-alerts__badge { padding: 0 var(--space-1); }
  .order-alerts__badge-icon { display: none; }
}
</style>
