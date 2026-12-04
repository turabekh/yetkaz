<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useClickPayStore } from '../../../core/stores/clickPay'
import AppButton from '../../base/AppButton.vue'

const { t } = useI18n()
const click = useClickPayStore()
const orderId = ref('')
const ready = computed(() => orderId.value.trim() !== '' && !click.simulating)

function run() {
  if (ready.value) void click.simulate(orderId.value)
}
</script>

<template>
  <section class="dev-click" data-test="dev-click">
    <h2 class="dev-click__title">{{ t('click.simTitle') }}</h2>
    <label class="dev-click__field">
      <span>{{ t('click.simOrder') }}</span>
      <input v-model="orderId" type="text" autocomplete="off" data-test="dev-click-order" @keydown.enter.prevent="run()">
    </label>
    <AppButton type="button" :disabled="!ready" :loading="click.simulating" :label="click.simulating ? t('click.simRunning') : t('click.simRun')" data-test="dev-click-run" @click="run()" />
    <p v-if="click.simulateError" class="dev-click__error" role="alert" data-test="dev-click-error"><q-icon name="o_error" size="20px" /><span>{{ translateErrorCode(t, click.simulateError) }}</span></p>
    <ul v-else-if="click.simulation" class="dev-click__result" role="status" data-test="dev-click-result">
      <li data-test="dev-click-prepare">{{ t('click.simPrepare', { error: click.simulation.prepare.error, note: click.simulation.prepare.error_note }) }}</li>
      <li v-if="click.simulation.complete" data-test="dev-click-complete">{{ t('click.simComplete', { error: click.simulation.complete.error, note: click.simulation.complete.error_note }) }}</li>
      <li v-else data-test="dev-click-no-complete">{{ t('click.simNoComplete') }}</li>
    </ul>
  </section>
</template>

<style scoped>
.dev-click { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.dev-click__title { margin: 0; font-size: var(--text-md); font-weight: 700; }
.dev-click__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.dev-click__field input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); font: inherit; background: var(--surface); color: var(--ink); }
.dev-click__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); }
.dev-click__result { margin: 0; padding-left: var(--space-4); font-family: var(--font-mono, ui-monospace, monospace); font-size: var(--text-sm); }
</style>
