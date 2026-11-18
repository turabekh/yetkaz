<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import StatusPill from '../../base/StatusPill.vue'
import { formatPhone } from '../../../core/domain/phone'
import type { AddressLabel } from '../../../core/domain/address'
import { translateErrorCode } from '../../../core/i18n/errors'
import { useAddressOwner } from './useAddressOwner'

const { t } = useI18n()
const router = useRouter()
const { addresses } = useAddressOwner()
const confirming = ref<string | null>(null)
const notice = ref<string | null>(null)
const labelKeys: Record<AddressLabel, string> = { home: 'address.labels.home', work: 'address.labels.work', other: 'address.labels.other' }
const errorText = computed(() => (addresses.errorCode ? translateErrorCode(t, addresses.errorCode) : ''))

function addNew() {
  void router.push({ name: 'customer-address-new' })
}

function edit(id: string) {
  void router.push({ name: 'customer-address-edit', params: { id } })
}

async function makeDefault(id: string) {
  notice.value = null
  if (await addresses.setDefault(id)) notice.value = t('address.defaultSet')
}

async function confirmRemove(id: string) {
  notice.value = null
  const ok = await addresses.remove(id)
  confirming.value = null
  if (ok) notice.value = t('address.removed')
}
</script>

<template>
  <q-page class="addresses">
    <h1 class="addresses__title">{{ t('address.listTitle') }}</h1>
    <p v-if="addresses.state === 'loading' && addresses.items.length === 0" class="addresses__status" role="status" data-test="addresses-loading">
      <q-spinner size="20px" />
      <span>{{ t('address.loading') }}</span>
    </p>
    <div v-else-if="addresses.state === 'error'" class="addresses__status addresses__status--error" role="alert" data-test="addresses-load-error">
      <span>{{ t('address.loadError') }}</span>
      <AppButton variant="secondary" :label="t('address.retry')" data-test="addresses-retry" @click="addresses.load()" />
    </div>
    <EmptyState v-else-if="addresses.state === 'ready' && addresses.items.length === 0" icon="o_place" :text="t('address.empty')" :action-label="t('address.add')" data-test="addresses-empty" @action="addNew" />
    <template v-else>
      <p v-if="errorText" class="addresses__status addresses__status--error" role="alert" data-test="addresses-error">{{ errorText }}</p>
      <p v-if="notice" class="addresses__status" role="status" data-test="addresses-notice">{{ notice }}</p>
      <p class="addresses__hint" data-test="addresses-default-hint">{{ t('address.defaultHint') }}</p>
      <ul class="addresses__list" data-test="address-list">
        <li v-for="item in addresses.items" :key="item.id" class="addresses__item" data-test="address-item">
          <div class="addresses__info">
            <span class="addresses__landmark" data-test="address-landmark">{{ item.landmark }}</span>
            <span v-if="item.label" class="addresses__meta" data-test="address-label">{{ t(labelKeys[item.label]) }}</span>
            <span class="addresses__meta">{{ formatPhone(item.phone) }}</span>
            <StatusPill v-if="item.is_default" tone="done" icon="o_check_circle" :label="t('address.default')" data-test="address-default" />
          </div>
          <div v-if="confirming === item.id" class="addresses__confirm" role="alertdialog" :aria-label="t('address.removeConfirm')" data-test="address-confirm">
            <span>{{ t('address.removeConfirm') }}</span>
            <AppButton variant="danger" :label="t('address.removeYes')" :loading="addresses.pending === `delete:${item.id}`" data-test="address-remove-yes" @click="confirmRemove(item.id)" />
            <AppButton variant="secondary" :label="t('address.cancel')" data-test="address-remove-no" @click="confirming = null" />
          </div>
          <div v-else class="addresses__actions">
            <AppButton v-if="!item.is_default" variant="secondary" icon="o_star_outline" :label="t('address.makeDefault')" :loading="addresses.pending === `default:${item.id}`" :disabled="addresses.pending !== null" data-test="address-make-default" @click="makeDefault(item.id)" />
            <AppButton variant="secondary" icon="o_edit" :label="t('address.edit')" data-test="address-edit" @click="edit(item.id)" />
            <AppButton variant="secondary" icon="o_delete" :label="t('address.remove')" :disabled="addresses.pending !== null" data-test="address-remove" @click="confirming = item.id" />
          </div>
        </li>
      </ul>
      <AppButton class="addresses__add" size="lg" block icon="o_add_location_alt" :label="t('address.add')" data-test="address-add" @click="addNew" />
    </template>
  </q-page>
</template>

<style scoped>
.addresses { display: flex; flex-direction: column; gap: var(--space-4); padding: var(--space-4); }
.addresses__title { margin: 0; font-size: var(--text-xl); font-weight: 800; }
.addresses__hint { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.addresses__status { display: flex; align-items: center; gap: var(--space-2); margin: 0; font-size: var(--text-md); color: var(--ink-2); }
.addresses__status--error { flex-direction: column; align-items: flex-start; color: var(--danger); }
.addresses__list { display: flex; flex-direction: column; gap: var(--space-3); margin: 0; padding: 0; list-style: none; }
.addresses__item { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-lg); background: var(--surface); }
.addresses__info { display: flex; flex-direction: column; gap: var(--space-1); align-items: flex-start; }
.addresses__landmark { font-size: var(--text-lg); font-weight: 700; }
.addresses__meta { font-size: var(--text-md); color: var(--ink-2); }
.addresses__actions, .addresses__confirm { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-2); }
.addresses__add { position: sticky; bottom: var(--space-4); }
</style>
