<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { localName } from '../../../core/domain/catalog'
import { useAliasesStore, type AliasProductRef } from '../../../core/stores/aliases'

defineProps<{ label: string }>()
const emit = defineEmits<{ pick: [product: AliasProductRef] }>()

const { t, locale } = useI18n()
const aliases = useAliasesStore()

const query = ref('')
const results = ref<AliasProductRef[]>([])
const state = ref<'idle' | 'loading' | 'ready' | 'error'>('idle')
let seq = 0
let stopped = false
let timer: ReturnType<typeof setTimeout> | undefined
const debounceMs = 250

async function find() {
  seq += 1
  const mine = seq
  if (!query.value.trim()) {
    results.value = []
    state.value = 'idle'
    return
  }
  state.value = 'loading'
  try {
    const found = await aliases.findProducts(query.value)
    if (stopped || mine !== seq) return
    results.value = found
    state.value = 'ready'
  } catch {
    if (stopped || mine !== seq) return
    results.value = []
    state.value = 'error'
  }
}

function onInput(event: Event) {
  query.value = (event.target as HTMLInputElement).value
  clearTimeout(timer)
  timer = setTimeout(() => void find(), debounceMs)
}

function pick(product: AliasProductRef) {
  clearTimeout(timer)
  emit('pick', product)
  seq += 1
  query.value = ''
  results.value = []
  state.value = 'idle'
}

onBeforeUnmount(() => {
  stopped = true
  clearTimeout(timer)
})
</script>

<template>
  <div class="alias-picker" data-test="product-picker">
    <label class="alias-picker__field">
      <span>{{ label }}</span>
      <input
        type="search"
        :value="query"
        :placeholder="t('aliases.productSearch')"
        data-test="product-picker-input"
        @input="onInput"
        @keydown.enter.prevent="find"
      >
    </label>
    <p v-if="state === 'loading'" class="alias-picker__note" data-test="product-picker-loading">{{ t('aliases.productSearching') }}</p>
    <p v-else-if="state === 'error'" class="alias-picker__note alias-picker__note--error" role="alert" data-test="product-picker-error">
      {{ t('aliases.productError') }}
    </p>
    <p v-else-if="state === 'ready' && results.length === 0" class="alias-picker__note" data-test="product-picker-empty">
      {{ t('aliases.productEmpty') }}
    </p>
    <ul v-if="results.length > 0" class="alias-picker__list">
      <li v-for="product in results" :key="product.id">
        <button type="button" class="alias-picker__option" data-test="product-picker-option" @click="pick(product)">
          {{ localName(product, locale) }}
        </button>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.alias-picker { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; }
.alias-picker__field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-xs); color: var(--ink-2); }
.alias-picker__field input {
  min-height: var(--touch);
  padding: 0 var(--space-2);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-size: var(--text-sm);
}
.alias-picker__note { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.alias-picker__note--error { color: var(--danger); }
.alias-picker__list { list-style: none; margin: 0; padding: 0; border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface); }
.alias-picker__option {
  width: 100%;
  min-height: var(--touch);
  padding: 0 var(--space-2);
  border: 0;
  background: transparent;
  color: var(--ink);
  font: inherit;
  font-size: var(--text-sm);
  text-align: left;
  cursor: pointer;
}
.alias-picker__option:hover { background: var(--surface-2); }
</style>
