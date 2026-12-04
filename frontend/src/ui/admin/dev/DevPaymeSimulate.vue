<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { translateErrorCode } from '../../../core/i18n/errors'
import { usePaymePayStore } from '../../../core/stores/paymePay'
import AppButton from '../../base/AppButton.vue'

const stepNames = ['CheckPerformTransaction', 'CreateTransaction', 'PerformTransaction']

const { t } = useI18n()
const payme = usePaymePayStore()
const orderId = ref('')
const ready = computed(() => orderId.value.trim() !== '' && !payme.simulating)
const lines = computed(() =>
  (payme.simulation?.steps ?? []).map((step, index) => {
    const name = stepNames[index] ?? String(index + 1)
    if (step.error) return { key: index, failed: true, text: t('payme.simError', { step: name, code: step.error.code }) }
    return { key: index, failed: false, text: t('payme.simOk', { step: name, result: JSON.stringify(step.result ?? {}) }) }
  })
)

function run() {
  if (ready.value) void payme.simulate(orderId.value)
}
</script>

<template>
  <section class="dev-payme" data-test="dev-payme">
    <h2 class="dev-payme__title">{{ t('payme.simTitle') }}</h2>
    <label class="dev-payme__field">
      <span>{{ t('payme.simOrder') }}</span>
      <input v-model="orderId" type="text" autocomplete="off" data-test="dev-payme-order" @keydown.enter.prevent="run()">
    </label>
    <AppButton type="button" :disabled="!ready" :loading="payme.simulating" :label="payme.simulating ? t('payme.simRunning') : t('payme.simRun')" data-test="dev-payme-run" @click="run()" />
    <p v-if="payme.simulateError" class="dev-payme__error" role="alert" data-test="dev-payme-error"><q-icon name="o_error" size="20px" /><span>{{ translateErrorCode(t, payme.simulateError) }}</span></p>
    <ul v-else-if="payme.simulation" class="dev-payme__result" role="status" data-test="dev-payme-result">
      <li v-for="line in lines" :key="line.key" :class="{ 'dev-payme__failed': line.failed }" :data-test="line.failed ? 'dev-payme-step-error' : 'dev-payme-step'">
        <q-icon :name="line.failed ? 'o_error' : 'o_check_circle'" size="16px" /><span>{{ line.text }}</span>
      </li>
      <li v-if="lines.length === 0" data-test="dev-payme-empty">{{ t('payme.simEmpty') }}</li>
    </ul>
  </section>
</template>

<style scoped>
.dev-payme { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.dev-payme__title { margin: 0; font-size: var(--text-md); font-weight: 700; }
.dev-payme__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.dev-payme__field input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); font: inherit; background: var(--surface); color: var(--ink); }
.dev-payme__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); }
.dev-payme__result { display: flex; flex-direction: column; gap: var(--space-1); margin: 0; padding: 0; list-style: none; font-family: var(--font-mono, ui-monospace, monospace); font-size: var(--text-sm); }
.dev-payme__result li { display: flex; align-items: center; gap: var(--space-2); overflow-wrap: anywhere; }
.dev-payme__failed { color: var(--danger); }
</style>
