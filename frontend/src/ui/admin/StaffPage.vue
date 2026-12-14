<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { staffLocales, type Role, type StaffLocale, type StaffMember } from '../../core/api/types'
import { formatAuditTime } from '../../core/domain/audit'
import { allRounderRoles, assignableRoles, canImpersonate, canManage, minPasswordLength, withAllRounder } from '../../core/domain/staff'
import { translateErrorCode, translateFieldErrors } from '../../core/i18n/errors'
import { useSessionStore } from '../../core/stores/session'
import { useStaffStore } from '../../core/stores/staff'
import AdminPageHeader from './AdminPageHeader.vue'
import AppButton from '../base/AppButton.vue'
import DataTable, { type DataColumn } from '../base/DataTable.vue'
import EmptyState from '../base/EmptyState.vue'
import StatusPill from '../base/StatusPill.vue'

type Panel =
  | { kind: 'create' }
  | { kind: 'roles'; member: StaffMember }
  | { kind: 'password'; member: StaffMember }
  | { kind: 'confirm'; member: StaffMember; active: boolean }

const { t, locale } = useI18n()
const staff = useStaffStore()
const session = useSessionStore()
const router = useRouter()
const viewingId = ref<string | null>(null)

const panel = ref<Panel | null>(null)
const username = ref('')
const password = ref('')
const selectedRoles = ref<Role[]>([])
const staffLocale = ref<StaffLocale>('uz')
const panelHeading = ref<HTMLElement | null>(null)
const addButton = ref<HTMLElement | null>(null)
let opener: HTMLElement | null = null

const roleOptions = computed(() => assignableRoles(session.roles))
const canPreset = computed(() => allRounderRoles.some((role) => roleOptions.value.includes(role)))
function applyAllRounder() {
  selectedRoles.value = withAllRounder(selectedRoles.value, roleOptions.value)
}
const listError = computed(() => (staff.errorCode ? translateErrorCode(t, staff.errorCode) : ''))
const actionError = computed(() => (staff.actionError ? translateErrorCode(t, staff.actionError.code) : ''))
const impersonationError = computed(() => (session.impersonationError ? translateErrorCode(t, session.impersonationError) : ''))
const fieldErrors = computed(() => translateFieldErrors(t, staff.actionError?.fields ?? null))

const columns = computed<DataColumn[]>(() => [
  { key: 'username', label: t('staffAdmin.username') },
  { key: 'roles', label: t('staffAdmin.roles') },
  { key: 'status', label: t('staffAdmin.status') },
  { key: 'updated', label: t('staffAdmin.lastChange') },
  { key: 'actions', label: t('staffAdmin.actions') }
])

const panelTitle = computed(() => {
  const current = panel.value
  if (!current) return ''
  if (current.kind === 'create') return t('staffAdmin.createTitle')
  if (current.kind === 'roles') return t('staffAdmin.rolesTitle', { name: current.member.username })
  if (current.kind === 'password') return t('staffAdmin.passwordTitle', { name: current.member.username })
  return t(current.active ? 'staffAdmin.confirmActivate' : 'staffAdmin.confirmDeactivate', { name: current.member.username })
})

function open(next: Panel) {
  staff.clearActionError()
  password.value = ''
  if (next.kind === 'create') {
    username.value = ''
    selectedRoles.value = []
    staffLocale.value = 'uz'
  }
  if (next.kind === 'roles') selectedRoles.value = next.member.roles.filter((role) => roleOptions.value.includes(role))
  opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
  panel.value = next
  void nextTick(() => {
    const heading = panelHeading.value
    if (!heading) return
    heading.focus()
    if (typeof heading.scrollIntoView === 'function') heading.scrollIntoView({ block: 'nearest' })
  })
}

function dismiss() {
  panel.value = null
  const target = opener?.isConnected ? opener : addButton.value?.querySelector('button') ?? addButton.value
  opener = null
  void nextTick(() => target?.focus())
}

function close() {
  staff.clearActionError()
  dismiss()
}

function rolesToSend(member: StaffMember): Role[] {
  const hidden = member.roles.filter((role) => !roleOptions.value.includes(role))
  return [...hidden, ...selectedRoles.value]
}

async function submit() {
  const current = panel.value
  if (!current) return
  let ok: boolean
  if (current.kind === 'create')
    ok = await staff.create({ username: username.value, password: password.value, roles: selectedRoles.value, locale: staffLocale.value })
  else if (current.kind === 'roles') ok = await staff.setRoles(current.member.id, rolesToSend(current.member))
  else if (current.kind === 'password') ok = await staff.resetPassword(current.member.id, password.value)
  else ok = await staff.setActive(current.member.id, current.active)
  if (ok) dismiss()
}

function manageable(member: StaffMember): boolean {
  return canManage(session.roles, member)
}

function isSelf(member: StaffMember): boolean {
  return member.id === session.me?.id
}

function impersonable(member: StaffMember): boolean {
  return canImpersonate({ id: session.me?.id ?? null, roles: session.roles, impersonating: session.impersonator !== null }, member)
}

async function viewAs(member: StaffMember) {
  viewingId.value = member.id
  const landing = await session.startImpersonation(member.id)
  viewingId.value = null
  if (landing) await router.push(landing)
}

onMounted(() => {
  session.clearImpersonationError()
  void staff.load()
})
</script>

<template>
  <q-page class="staff-page">
    <AdminPageHeader :title="t('staffAdmin.title')">
      <template #action>
        <span ref="addButton" class="staff-page__add">
          <AppButton icon="o_person_add" :label="t('staffAdmin.add')" data-test="staff-add" @click="open({ kind: 'create' })" />
        </span>
      </template>
    </AdminPageHeader>

    <form v-if="panel" class="staff-panel" :aria-label="panelTitle" data-test="staff-panel" @submit.prevent="submit">
      <h2 ref="panelHeading" class="staff-panel__title" tabindex="-1" data-test="staff-panel-title">{{ panelTitle }}</h2>

      <label v-if="panel.kind === 'create'" class="staff-field">
        <span>{{ t('staffAdmin.username') }}</span>
        <input
          v-model="username"
          autocomplete="off"
          autocapitalize="none"
          :aria-invalid="fieldErrors.username ? true : undefined"
          :aria-describedby="fieldErrors.username ? 'staff-username-error' : undefined"
          data-test="staff-username"
        >
        <small v-if="fieldErrors.username" id="staff-username-error" class="staff-field__error" data-test="staff-username-error">{{ fieldErrors.username }}</small>
      </label>

      <label v-if="panel.kind === 'create' || panel.kind === 'password'" class="staff-field">
        <span>{{ panel.kind === 'create' ? t('staffAdmin.password') : t('staffAdmin.newPassword') }}</span>
        <input
          v-model="password"
          type="password"
          autocomplete="new-password"
          :minlength="minPasswordLength"
          :aria-invalid="fieldErrors.password ? true : undefined"
          :aria-describedby="fieldErrors.password ? 'staff-password-hint staff-password-error' : 'staff-password-hint'"
          data-test="staff-password"
        >
        <small id="staff-password-hint" class="staff-field__hint">{{ t('staffAdmin.passwordHint') }}</small>
        <small v-if="fieldErrors.password" id="staff-password-error" class="staff-field__error">{{ fieldErrors.password }}</small>
      </label>

      <fieldset
        v-if="panel.kind === 'create' || panel.kind === 'roles'"
        class="staff-roles"
        :aria-describedby="fieldErrors.roles ? 'staff-roles-error' : undefined"
      >
        <legend>{{ t('staffAdmin.roles') }}</legend>
        <div v-if="canPreset" class="staff-roles__preset">
          <AppButton variant="secondary" icon="o_done_all" block :label="t('staffAdmin.allRounder')" data-test="staff-all-rounder" @click="applyAllRounder" />
          <small class="staff-field__hint" data-test="staff-all-rounder-hint">{{ t('staffAdmin.allRounderHint') }}</small>
        </div>
        <label v-for="role in roleOptions" :key="role" class="staff-roles__option">
          <input v-model="selectedRoles" type="checkbox" :value="role" :data-test="`staff-role-${role}`">
          <span>{{ t(`staffAdmin.role.${role}`) }}</span>
        </label>
        <small v-if="fieldErrors.roles" id="staff-roles-error" class="staff-field__error">{{ fieldErrors.roles }}</small>
      </fieldset>

      <label v-if="panel.kind === 'create'" class="staff-field">
        <span>{{ t('staffAdmin.locale') }}</span>
        <select v-model="staffLocale" data-test="staff-locale">
          <option v-for="code in staffLocales" :key="code" :value="code">{{ t(`staffAdmin.localeName.${code}`) }}</option>
        </select>
      </label>

      <p v-if="actionError" class="staff-panel__error" role="alert" data-test="staff-action-error">
        <q-icon name="o_error" size="20px" />
        <span>{{ actionError }}</span>
      </p>

      <div class="staff-panel__actions">
        <AppButton variant="quiet" :label="t('staffAdmin.cancel')" data-test="staff-cancel" @click="close" />
        <AppButton
          type="submit"
          :variant="panel.kind === 'confirm' && !panel.active ? 'danger' : 'primary'"
          :label="panel.kind === 'create' ? t('staffAdmin.create') : panel.kind === 'confirm' ? t('staffAdmin.confirm') : t('staffAdmin.save')"
          :loading="staff.pending"
          data-test="staff-submit"
        />
      </div>
    </form>

    <p v-if="impersonationError" class="staff-page__error" role="alert" data-test="impersonation-start-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ impersonationError }}</span>
    </p>

    <p class="staff-page__live" role="status" aria-live="polite" data-test="staff-live">{{ staff.savedId ? t('staffAdmin.saved') : '' }}</p>

    <div v-if="staff.state === 'loading' || staff.state === 'idle'" class="staff-page__status" data-test="staff-loading">
      <q-spinner size="24px" />
      <span>{{ t('base.loading') }}</span>
    </div>
    <div v-else-if="staff.state === 'error'" class="staff-page__error" role="alert" data-test="staff-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ listError }}</span>
      <AppButton variant="secondary" :label="t('staffAdmin.retry')" @click="staff.load()" />
    </div>
    <EmptyState v-else-if="staff.items.length === 0" :text="t('staffAdmin.empty')" icon="o_group" data-test="staff-empty" />
    <DataTable v-else :columns="columns" :rows="staff.items">
      <template #cell-username="{ row }">
        <span :data-test="`staff-row-${row.username}`">{{ row.username }}</span>
        <span v-if="row.id === session.me?.id" class="staff-page__you">({{ t('staffAdmin.you') }})</span>
        <q-icon v-if="staff.savedId === row.id" name="o_check_circle" size="16px" :aria-label="t('staffAdmin.saved')" data-test="staff-saved" />
      </template>
      <template #cell-roles="{ row }">
        <span class="staff-page__roles" data-test="staff-roles">
          <StatusPill v-for="role in row.roles" :key="role" tone="neutral" icon="o_badge" :label="t(`staffAdmin.role.${role}`)" />
        </span>
      </template>
      <template #cell-status="{ row }">
        <StatusPill
          :tone="row.active ? 'done' : 'neutral'"
          :icon="row.active ? 'o_check_circle' : 'o_block'"
          :label="row.active ? t('staffAdmin.active') : t('staffAdmin.inactive')"
          data-test="staff-status"
        />
      </template>
      <template #cell-updated="{ row }">{{ formatAuditTime(row.updated_at, locale) }}</template>
      <template #cell-actions="{ row }">
        <span v-if="manageable(row)" class="staff-page__actions" :data-test="`staff-actions-${row.username}`">
          <AppButton variant="quiet" icon="o_badge" :label="t('staffAdmin.editRoles')" data-test="staff-edit-roles" @click="open({ kind: 'roles', member: row })" />
          <AppButton variant="quiet" icon="o_key" :label="t('staffAdmin.resetPassword')" data-test="staff-reset-password" @click="open({ kind: 'password', member: row })" />
          <AppButton
            v-if="impersonable(row)"
            variant="quiet"
            icon="o_visibility"
            :label="t('staffAdmin.viewAs')"
            :loading="viewingId === row.id"
            :disabled="session.impersonationPending && viewingId !== row.id"
            data-test="staff-view-as"
            @click="viewAs(row)"
          />
          <AppButton
            v-if="row.active && !isSelf(row)"
            variant="quiet"
            icon="o_block"
            :label="t('staffAdmin.deactivate')"
            data-test="staff-deactivate"
            @click="open({ kind: 'confirm', member: row, active: false })"
          />
          <AppButton
            v-else-if="!row.active"
            variant="quiet"
            icon="o_check_circle"
            :label="t('staffAdmin.activate')"
            data-test="staff-activate"
            @click="open({ kind: 'confirm', member: row, active: true })"
          />
        </span>
      </template>
    </DataTable>
  </q-page>
</template>

<style scoped>
.staff-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.staff-page__status, .staff-page__error { display: flex; align-items: center; gap: var(--space-2); }
.staff-page__status { color: var(--ink-2); }
.staff-page__error { color: var(--danger); flex-wrap: wrap; }
.staff-page__roles, .staff-page__actions { display: inline-flex; gap: var(--space-1); flex-wrap: wrap; }
.staff-page__live { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
.staff-page__you { margin-left: var(--space-1); color: var(--ink-2); }
.staff-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  max-width: 480px;
  padding: var(--space-4);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
}
.staff-panel__title { margin: 0; font-size: var(--text-lg); line-height: 1.3; }
.staff-panel__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; color: var(--danger); }
.staff-panel__actions { display: flex; justify-content: flex-end; gap: var(--space-2); flex-wrap: wrap; }
.staff-field { display: flex; flex-direction: column; gap: var(--space-1); font-size: var(--text-sm); }
.staff-field input, .staff-field select {
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
}
.staff-field__hint { color: var(--ink-2); }
.staff-field__error { color: var(--danger); }
.staff-roles { display: flex; flex-wrap: wrap; gap: var(--space-2); margin: 0; padding: 0; border: 0; }
.staff-roles legend { margin-bottom: var(--space-1); font-size: var(--text-sm); }
.staff-roles__preset { display: flex; flex-direction: column; gap: var(--space-1); flex-basis: 100%; }
.staff-roles__option { display: inline-flex; align-items: center; gap: var(--space-2); min-height: var(--touch); padding-right: var(--space-3); }
@media (max-width: 599px) {
  .staff-page { padding: var(--space-3) var(--space-4) var(--space-4); gap: var(--space-3); }
  .staff-page__actions, .staff-page__roles { flex-wrap: nowrap; }
}
</style>
