<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { Order } from '../../../core/api/orders'
import { useFriendlyDate } from '../../base/friendlyDate'
import { trackingOf, type StepState } from '../../../core/domain/orderTracking'

const props = defineProps<{ order: Order }>()
const { t } = useI18n()
const friendly = useFriendlyDate()
const tracking = computed(() => trackingOf(props.order))
const shown = computed(() => {
  const steps = tracking.value.steps
  const current = steps.findIndex((step) => step.state === 'current')
  const index = current >= 0 ? current : steps.reduce((last, step, at) => (step.state === 'done' ? at : last), 0)
  return { step: steps[index], n: index + 1, total: steps.length }
})

const stepIcon: Record<StepState, string> = { done: 'o_check_circle', current: 'o_radio_button_checked', upcoming: 'o_radio_button_unchecked' }
</script>

<template>
  <section class="tracking" data-test="order-tracking">
    <div v-if="tracking.special" :class="['tracking__special', `tracking__special--${tracking.special.tone}`]" role="status" :data-state="tracking.special.status" data-test="tracking-special">
      <q-icon :name="tracking.special.icon" size="24px" />
      <div class="tracking__special-text">
        <strong>{{ t(`orders.status.${tracking.special.status}`) }}</strong>
        <span v-if="tracking.special.reason" data-test="tracking-reason">{{ t('orders.tracking.reason', { reason: tracking.special.reason }) }}</span>
        <span v-else>{{ t(`orders.tracking.hint.${tracking.special.status}`) }}</span>
      </div>
    </div>
    <details class="tracking__box" data-test="tracking-box">
      <summary class="tracking__now" data-test="tracking-now">
        <q-icon :name="shown.step ? stepIcon[shown.step.state] : stepIcon.upcoming" size="22px" class="tracking__now-icon" />
        <strong v-if="shown.step" class="tracking__now-label" data-test="tracking-now-label">{{ t(`orders.status.${shown.step.status}`) }}</strong>
        <span class="tracking__now-count">{{ t('orders.tracking.step', { n: shown.n, total: shown.total }) }}</span>
        <span class="tracking__now-all">{{ t('orders.tracking.steps') }}</span>
        <q-icon name="o_expand_more" size="20px" class="tracking__chevron" />
      </summary>
      <ol class="tracking__steps" :aria-label="t('orders.tracking.title')">
        <li
          v-for="step in tracking.steps"
          :key="step.status"
          :class="['tracking__step', `tracking__step--${step.state}`]"
          :data-state="step.state"
          :aria-current="step.state === 'current' ? 'step' : undefined"
          data-test="tracking-step"
        >
          <q-icon :name="stepIcon[step.state]" size="24px" class="tracking__icon" />
          <span class="tracking__label" data-test="tracking-label">{{ t(`orders.status.${step.status}`) }}</span>
          <span class="tracking__state">{{ t(`orders.tracking.state.${step.state}`) }}</span>
          <span v-if="step.at" class="tracking__time" data-test="tracking-time">{{ friendly(step.at) }}</span>
        </li>
      </ol>
    </details>
  </section>
</template>

<style scoped>
.tracking { display: flex; flex-direction: column; gap: var(--space-3); }
.tracking__special { display: flex; align-items: flex-start; gap: var(--space-2); padding: var(--space-3); border-radius: var(--radius-lg); border: 1px solid var(--line); background: var(--surface); }
.tracking__special--danger { color: var(--danger); border-color: var(--danger); }
.tracking__special--attention { color: var(--attention); border-color: var(--attention); }
.tracking__special-text { display: flex; flex-direction: column; gap: var(--space-1); color: var(--ink); }
.tracking__box { border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.tracking__now { display: flex; align-items: center; gap: var(--space-2); min-height: var(--touch); padding: 0 var(--space-3); cursor: pointer; list-style: none; }
.tracking__now::-webkit-details-marker { display: none; }
.tracking__now:focus-visible { outline: 2px solid var(--primary); border-radius: var(--radius-lg); }
.tracking__now-icon { color: var(--primary); }
.tracking__now-count { color: var(--ink-2); font-size: var(--text-sm); }
.tracking__now-all { margin-left: auto; color: var(--primary); font-size: var(--text-sm); font-weight: 600; }
.tracking__chevron { color: var(--ink-2); }
.tracking__box[open] .tracking__chevron { transform: rotate(180deg); }
.tracking__box .tracking__steps { padding: 0 var(--space-3) var(--space-2); border: 0; background: none; }
.tracking__steps { display: flex; flex-direction: column; margin: 0; padding: 0; list-style: none; }
.tracking__step { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 0 var(--space-2); min-height: var(--touch); padding: var(--space-1) 0; color: var(--ink-2); }
.tracking__step--done { color: var(--ink); }
.tracking__step--done .tracking__icon { color: var(--primary); }
.tracking__step--current { color: var(--ink); font-weight: 700; }
.tracking__step--current .tracking__icon { color: var(--primary); }
.tracking__state { grid-column: 2; font-size: var(--text-xs); color: var(--ink-2); font-weight: 400; }
.tracking__time { grid-column: 3; grid-row: 1 / span 2; font-size: var(--text-sm); color: var(--ink-2); font-weight: 400; }
@media (max-width: 599px) {
  .tracking__steps { padding: var(--space-1) var(--space-3); background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-lg); }
  .tracking__step { min-height: 36px; padding: 2px 0; font-size: var(--text-sm); }
  .tracking__step--upcoming .tracking__state, .tracking__step--done .tracking__state { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  .tracking__step .tracking__icon { font-size: 20px !important; }
  .tracking__time { font-size: var(--text-xs); }
}
</style>
