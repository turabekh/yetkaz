<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton from '../../base/AppButton.vue'
import MoneyText from '../../base/MoneyText.vue'
import { translateErrorCode } from '../../../core/i18n/errors'
import { usePosStore } from '../../../core/stores/pos'

const { t } = useI18n()
const pos = usePosStore()
const errorText = computed(() => (pos.errorCode ? translateErrorCode(t, pos.errorCode) : ''))
const confirming = ref(false)

async function confirmClose() {
  await pos.closeShift()
  confirming.value = false
}

function onClosing(event: Event) {
  const input = event.target as HTMLInputElement
  pos.setClosingText(input.value)
  confirming.value = false
  input.value = pos.closingText
}
onMounted(() => {
  pos.closed = null
  void pos.loadShift()
})
</script>

<template>
  <q-page class="pos-shift">
    <h1 class="pos-shift__title">{{ t(pos.closed ? 'pos.closedTitle' : 'pos.closeTitle') }}</h1>

    <dl v-if="pos.closed" class="pos-shift__result" data-test="shift-result">
      <dt>{{ t('pos.expected') }}</dt>
      <dd><MoneyText :amount="pos.closed.expected_cash ?? 0" size="lg" data-test="shift-expected" /></dd>
      <dt>{{ t('pos.counted') }}</dt>
      <dd><MoneyText :amount="pos.closed.closing_cash ?? 0" size="lg" data-test="shift-counted" /></dd>
      <dt>{{ t('pos.difference') }}</dt>
      <dd><MoneyText :amount="pos.closed.difference ?? 0" size="lg" data-test="shift-difference" /></dd>
    </dl>
    <router-link v-if="pos.closed" :to="{ name: 'staff-pos-shift-report', params: { id: pos.closed.id } }" class="pos-shift__link" data-test="shift-report-link">{{ t('posDocs.reportLink') }}</router-link>
    <p v-else-if="pos.shiftState === 'loading' && !pos.shift" class="pos-shift__hint">{{ t('pos.loading') }}</p>
    <div v-else-if="pos.shiftState === 'error'">
      <p class="pos-shift__error" role="alert" data-test="shift-load-error">{{ t('pos.loadError') }}</p>
      <AppButton :label="t('pos.retry')" variant="secondary" icon="refresh" @click="pos.loadShift()" />
    </div>
    <p v-else-if="!pos.shift" class="pos-shift__hint" data-test="no-shift">{{ t('pos.noShift') }}</p>
    <form v-else class="pos-shift__form" data-test="close-shift" @submit.prevent="confirming = true">
      <label class="pos-shift__field">
        <span>{{ t('pos.closingCash') }}</span>
        <input :value="pos.closingText" type="text" inputmode="numeric" class="pos-shift__input" data-test="closing-cash" @input="onClosing">
      </label>
      <label class="pos-shift__field">
        <span>{{ t('pos.note') }}</span>
        <textarea v-model="pos.note" maxlength="500" rows="2" class="pos-shift__input pos-shift__note" data-test="closing-note" />
      </label>
      <p v-if="errorText" class="pos-shift__error" role="alert" data-test="shift-error">{{ errorText }}</p>
      <template v-if="confirming">
        <p class="pos-shift__error" data-test="close-confirm-text">{{ t('pos.closeConfirm') }}</p>
        <AppButton :label="t('pos.closeConfirmYes')" variant="danger" size="lg" block icon="lock" :loading="pos.closing" data-test="close-shift-confirm" @click="confirmClose" />
        <AppButton :label="t('pos.closeCancel')" variant="quiet" block data-test="close-shift-cancel" @click="confirming = false" />
      </template>
      <AppButton v-else type="submit" :label="t('pos.closeShift')" size="lg" block icon="lock" :disabled="!pos.closingText" data-test="close-shift-submit" />
    </form>

    <router-link :to="{ name: 'staff-pos' }" class="pos-shift__link" data-test="back-to-till">{{ t('pos.backToTill') }}</router-link>
  </q-page>
</template>

<style scoped>
.pos-shift { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.pos-shift__title { font-size: var(--text-2xl); line-height: 1.2; margin: 0; }
.pos-shift__hint { color: var(--ink-2); margin: 0; }
.pos-shift__error { color: var(--danger); margin: 0; }
.pos-shift__form { display: flex; flex-direction: column; gap: var(--space-3); }
.pos-shift__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); color: var(--ink-2); }
.pos-shift__input {
  min-height: var(--touch); padding: var(--space-2) var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-sm);
  font: inherit; font-size: var(--text-lg); color: var(--ink); background: var(--surface);
}
.pos-shift__note { font-size: var(--text-md); }
.pos-shift__result { display: grid; grid-template-columns: 1fr auto; gap: var(--space-2) var(--space-4); margin: 0; align-items: baseline; }
.pos-shift__result dd { margin: 0; text-align: right; }
.pos-shift__link { min-height: var(--touch); display: inline-flex; align-items: center; color: var(--primary); font-weight: 600; }
</style>
