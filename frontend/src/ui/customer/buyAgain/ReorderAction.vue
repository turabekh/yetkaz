<script setup lang="ts">
import { computed, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import AppButton, { type ButtonVariant } from '../../base/AppButton.vue'
import { localName } from '../../../core/domain/catalog'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useBuyAgainStore } from '../../../core/stores/buyAgain'

const props = withDefaults(defineProps<{ orderId: string; block?: boolean; compact?: boolean; variant?: ButtonVariant | undefined }>(), { block: false, compact: false, variant: undefined })
const { t, locale } = useI18n()
const buyAgain = useBuyAgainStore()
const outcome = computed(() => (buyAgain.outcome?.orderId === props.orderId ? buyAgain.outcome : null))
const error = computed(() => (buyAgain.reorderErrorOrder === props.orderId ? buyAgain.reorderError : null))
const busy = computed(() => buyAgain.reorderingId === props.orderId)

function run() {
  void buyAgain.reorder(props.orderId)
}

onUnmounted(() => {
  if (outcome.value || error.value) buyAgain.clearOutcome()
})
</script>

<template>
  <div class="reorder" :class="{ 'reorder--compact': compact }" data-test="reorder">
    <AppButton
      class="reorder__button"
      icon="o_replay"
      :block="block"
      :icon-only="compact"
      :variant="variant ?? (compact ? 'quiet' : 'secondary')"      :loading="busy"
      :disabled="buyAgain.reorderingId !== null"
      :label="busy ? t('buyAgain.reordering') : t('buyAgain.reorder')"
      type="button"
      data-test="reorder-button"
      @click="run"
    />
    <div role="status" class="reorder__live" data-test="reorder-live">
      <div v-if="outcome" class="reorder__notice" data-test="reorder-notice">
        <p class="reorder__line">
          <q-icon :name="outcome.addedCount > 0 ? 'o_check_circle' : 'o_info'" size="20px" />
          <span data-test="reorder-summary">{{ outcome.addedCount > 0 ? t('buyAgain.done') : t('buyAgain.noneAdded') }}</span>
        </p>
        <template v-if="outcome.skipped.length > 0">
          <p class="reorder__line reorder__line--warn"><q-icon name="o_warning" size="20px" /><span>{{ t('buyAgain.skippedTitle') }}</span></p>
          <ul class="reorder__skipped">
            <li v-for="item in outcome.skipped" :key="item.product_id" data-test="reorder-skipped">
              {{ t('buyAgain.skippedItem', { name: localName(item, locale), reason: t(`buyAgain.reason.${item.reason}`) }) }}
            </li>
          </ul>
        </template>
        <router-link :to="{ name: 'customer-cart' }" class="reorder__cart" data-test="reorder-cart-link">{{ t('buyAgain.openCart') }}</router-link>
      </div>
    </div>
    <p v-if="error" class="reorder__line reorder__line--error" role="alert" data-test="reorder-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ translateErrorCode(t, error) }}</span>
    </p>
  </div>
</template>

<style scoped>
.reorder { display: flex; flex-direction: column; gap: var(--space-2); }
.reorder--compact { display: contents; }
.reorder--compact .reorder__button { grid-column: 2; grid-row: 1; align-self: center; padding: 0; }
.reorder--compact .reorder__live, .reorder--compact .reorder__line--error { grid-column: 1 / -1; padding-bottom: var(--space-3); }
.reorder__notice { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.reorder__live:empty { display: none; }
.reorder__line { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.reorder__line--warn { color: var(--attention); font-weight: 600; }
.reorder__line--error { color: var(--danger); }
.reorder__skipped { margin: 0; padding-left: var(--space-6); }
.reorder__cart { display: inline-flex; align-items: center; min-height: var(--touch); font-weight: 600; color: var(--primary); }
.reorder__cart:focus-visible { outline: 2px solid var(--primary); }
</style>
