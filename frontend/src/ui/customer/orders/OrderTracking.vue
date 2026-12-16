<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Order } from '../../../core/api/orders'
import { useFriendlyDate } from '../../base/friendlyDate'
import { statusIconOf, statusSentenceKey, trackingOf } from '../../../core/domain/orderTracking'

const props = defineProps<{ order: Order }>()
const { t } = useI18n()
const friendly = useFriendlyDate()
const tracking = computed(() => trackingOf(props.order))
const special = computed(() => tracking.value.special)
const sentenceKey = computed(() => statusSentenceKey(props.order.status))
</script>

<template>
  <section class="tracking" :aria-label="t('orders.tracking.title')" data-test="order-tracking">
    <p class="tracking__caption" data-test="tracking-caption">{{ t('orders.tracking.title') }}</p>
    <div
      :class="['tracking__head', `tracking__head--${special?.tone ?? 'primary'}`]"
      role="status"
      :data-state="order.status"
      :data-test="special ? 'tracking-special' : 'tracking-head'"
    >
      <q-icon :name="special?.icon ?? statusIconOf(order.status)" size="28px" class="tracking__head-icon" />
      <div class="tracking__head-text">
        <strong class="tracking__now-label" data-test="tracking-now-label">{{ t(`orders.status.${order.status}`) }}</strong>
        <span v-if="special?.reason" class="tracking__sentence" data-test="tracking-reason">{{ t('orders.tracking.reason', { reason: special.reason }) }}</span>
        <span v-else-if="sentenceKey" class="tracking__sentence" data-test="tracking-sentence">{{ t(sentenceKey) }}</span>
      </div>
    </div>
    <ol class="tracking__steps" :aria-label="t('orders.tracking.stepsLabel')">
      <li
        v-for="step in tracking.steps"
        :key="step.status"
        :class="['tracking__step', `tracking__step--${step.state}`]"
        :data-state="step.state"
        :aria-current="step.state === 'current' ? 'step' : undefined"
        data-test="tracking-step"
      >
        <span class="tracking__marker" aria-hidden="true">
          <q-icon v-if="step.state === 'done'" name="o_check" size="16px" />
        </span>
        <span class="tracking__label" data-test="tracking-label">{{ t(`orders.status.${step.status}`) }}</span>
        <span class="tracking__sr" data-test="tracking-state">{{ t(`orders.tracking.state.${step.state}`) }}</span>
        <span v-if="step.at" class="tracking__time" data-test="tracking-time">{{ friendly(step.at) }}</span>
        <span v-else-if="step.state === 'current'" class="tracking__chip" aria-hidden="true" data-test="tracking-now-chip">{{ t('orders.tracking.nowChip') }}</span>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.tracking { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.tracking__caption { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.tracking__head { display: flex; align-items: flex-start; gap: var(--space-3); }
.tracking__head-icon { flex: none; margin-top: 2px; }
.tracking__head--primary .tracking__head-icon { color: var(--primary); }
.tracking__head--danger .tracking__head-icon { color: var(--danger); }
.tracking__head--attention .tracking__head-icon { color: var(--attention); }
.tracking__head--neutral .tracking__head-icon { color: var(--ink-2); }
.tracking__head-text { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; }
.tracking__now-label { font-size: var(--text-xl); font-weight: 800; line-height: 28px; color: var(--ink); }
.tracking__sentence { font-size: var(--text-md); color: var(--ink); overflow-wrap: anywhere; }
.tracking__steps { display: flex; flex-direction: column; margin: var(--space-2) 0 0; padding: var(--space-2) 0 0; list-style: none; border-top: 1px solid var(--line); }
.tracking__step { position: relative; display: grid; grid-template-columns: 24px 1fr auto; align-items: center; gap: var(--space-3); min-height: 40px; color: var(--ink-2); }
.tracking__step:not(:last-child)::after { content: ''; position: absolute; left: 11px; top: calc(50% + 12px); width: 2px; height: calc(100% - 24px); background: var(--line-strong); }
.tracking__step--done:not(:last-child)::after { background: var(--primary); }
.tracking__marker { position: relative; display: inline-flex; align-items: center; justify-content: center; box-sizing: border-box; width: 24px; height: 24px; border: 2px solid var(--line-strong); border-radius: var(--radius-pill); background: var(--surface); }
.tracking__step--done { color: var(--ink); }
.tracking__step--done .tracking__marker { border-color: var(--primary); background: var(--primary); color: var(--ink-inverse); }
.tracking__step--current { color: var(--ink); font-weight: 700; }
.tracking__step--current .tracking__marker { border-color: var(--primary); }
.tracking__step--current .tracking__marker::before { content: ''; width: 10px; height: 10px; border-radius: var(--radius-pill); background: var(--primary); }
.tracking__step--current .tracking__marker::after { content: ''; position: absolute; inset: -2px; border: 2px solid var(--primary); border-radius: var(--radius-pill); animation: tracking-pulse 1.8s ease-out infinite; }
.tracking__label { min-width: 0; }
.tracking__time { font-size: var(--text-sm); font-weight: 400; color: var(--ink-2); white-space: nowrap; }
.tracking__chip { padding: 2px var(--space-2); border-radius: var(--radius-pill); background: var(--primary-tint); color: var(--primary); font-size: var(--text-xs); font-weight: 700; }
.tracking__sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
@keyframes tracking-pulse {
  from { transform: scale(1); opacity: 0.7; }
  to { transform: scale(1.7); opacity: 0; }
}
@media (prefers-reduced-motion: reduce) {
  .tracking__step--current .tracking__marker::after { animation: none; opacity: 0; }
}
</style>
