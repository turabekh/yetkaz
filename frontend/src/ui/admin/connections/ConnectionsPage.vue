<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AdminPageHeader from '../AdminPageHeader.vue'
import {
  cardHasShopValues,
  cardUsesPlatform,
  connectionCards,
  isCardConfigured,
  telegramTokenKey,
  type ConnectionCard,
  type ConnectionCardId,
  type ConnectionField
} from '../../../core/domain/connections'
import { errorKey, fieldErrorKey, translateErrorCode } from '../../../core/i18n/errors'
import { useConnectionsStore } from '../../../core/stores/connections'
import { useSettingsStore } from '../../../core/stores/settings'
import AppButton from '../../base/AppButton.vue'
import StatusPill from '../../base/StatusPill.vue'

const { t } = useI18n()
const settings = useSettingsStore()
const connections = useConnectionsStore()

const revealed = ref<Record<string, boolean>>({})
const confirming = ref<ConnectionCardId | null>(null)

const listError = computed(() => (settings.errorCode ? translateErrorCode(t, settings.errorCode) : ''))

const telegramLine = computed(() => {
  const status = connections.telegram
  switch (connections.telegramState) {
    case 'ok':
      return {
        tone: 'ok',
        icon: 'o_check_circle',
        text: status?.bot_username
          ? t('connections.telegram.connected', { username: status.bot_username })
          : t('connections.telegram.connectedNoName')
      }
    case 'pending':
      return { tone: 'pending', icon: 'o_sync', text: t('connections.telegram.pending') }
    case 'error':
      return {
        tone: 'error',
        icon: 'o_error',
        text: status?.last_error
          ? t('connections.telegram.error', { error: status.last_error })
          : t('connections.telegram.errorUnknown')
      }
    case 'not_configured':
      return { tone: 'off', icon: 'o_link_off', text: t('connections.telegram.notConnected') }
    default:
      return null
  }
})

function inputId(field: ConnectionField): string {
  return `connection-${field.key}`
}

function placeholderOf(field: ConnectionField): string {
  if (!field.secret) return ''
  const setting = connections.settingOf(field.key)
  if (setting?.hint) return t('connections.hintSaved', { hint: setting.hint })
  return setting?.is_set ? t('connections.secretSaved') : t('connections.secretEmpty')
}

function errorText(card: ConnectionCard): string {
  const error = connections.errors[card.id]
  if (!error) return ''
  if (error.key === telegramTokenKey && error.code === 'settings.invalid') return t('connections.telegram.invalidToken')
  return error.reason ? t(fieldErrorKey(error.reason)) : t(errorKey(error.code))
}

function onInput(key: string, event: Event) {
  connections.setDraft(key, (event.target as HTMLInputElement).value)
}

function toggleReveal(key: string) {
  revealed.value = { ...revealed.value, [key]: !revealed.value[key] }
}

async function save(card: ConnectionCard) {
  confirming.value = null
  await connections.saveCard(card.id)
  revealed.value = {}
}

async function disconnect(card: ConnectionCard) {
  confirming.value = null
  await connections.clearCard(card.id)
}

onMounted(() => {
  void connections.open()
})

onBeforeUnmount(() => {
  connections.close()
})
</script>

<template>
  <q-page class="connections-page">
    <AdminPageHeader :title="t('connections.title')" />
    <p class="connections-page__intro">{{ t('connections.intro') }}</p>

    <div v-if="settings.state === 'loading' || settings.state === 'idle'" class="connections-page__status" data-test="connections-loading">
      <q-spinner size="24px" />
      <span>{{ t('base.loading') }}</span>
    </div>
    <div v-else-if="settings.state === 'error'" class="connections-page__error" role="alert" data-test="connections-error">
      <q-icon name="o_error" size="20px" />
      <span>{{ listError }}</span>
      <AppButton variant="secondary" :label="t('settings.retry')" @click="connections.open()" />
    </div>
    <template v-else>
      <section
        v-for="card in connectionCards"
        :key="card.id"
        class="connection-card"
        :data-card="card.id"
        data-test="connection-card"
      >
        <header class="connection-card__head">
          <q-icon :name="card.icon" size="24px" />
          <h2 class="connection-card__title">{{ t(`connections.cards.${card.id}`) }}</h2>
          <StatusPill
            v-if="isCardConfigured(card, settings.items)"
            tone="done"
            icon="o_check_circle"
            :label="t('connections.configured')"
            data-test="connection-chip"
          />
          <StatusPill v-else tone="attention" icon="o_error_outline" :label="t('connections.incomplete')" data-test="connection-chip" />
        </header>

        <p
          v-if="card.id === 'telegram' && telegramLine"
          class="connection-card__state"
          :class="`connection-card__state--${telegramLine.tone}`"
          role="status"
          :data-state="connections.telegramState"
          data-test="telegram-status"
        >
          <q-icon :name="telegramLine.icon" size="20px" />
          <span>{{ telegramLine.text }}</span>
        </p>

        <p v-if="cardUsesPlatform(card, settings.items)" class="connection-card__note" data-test="connection-platform-note">
          <q-icon name="o_info" size="16px" />
          <span>{{ t('connections.fromPlatform') }}</span>
        </p>

        <div v-for="field in card.fields" :key="field.key" class="connection-field" :data-key="field.key" data-test="connection-field">
          <label class="connection-field__label" :for="inputId(field)">{{ t(`connections.fields.${field.label}`) }}</label>
          <div class="connection-field__row">
            <input
              :id="inputId(field)"
              :type="field.secret && !revealed[field.key] ? 'password' : 'text'"
              :value="connections.drafts[field.key] ?? ''"
              :placeholder="placeholderOf(field)"
              :autocomplete="field.secret ? 'new-password' : 'off'"
              spellcheck="false"
              autocapitalize="off"
              data-test="connection-input"
              @input="onInput(field.key, $event)"
              @keydown.enter.prevent="save(card)"
            >
            <AppButton
              v-if="field.secret"
              variant="quiet"
              icon-only
              :icon="revealed[field.key] ? 'o_visibility_off' : 'o_visibility'"
              :label="revealed[field.key] ? t('connections.hide') : t('connections.show')"
              data-test="connection-reveal"
              @click="toggleReveal(field.key)"
            />
          </div>
        </div>

        <p v-if="errorText(card)" class="connection-card__error" role="alert" data-test="connection-error">
          <q-icon name="o_error" size="16px" />
          <span>{{ errorText(card) }}</span>
        </p>
        <p v-else-if="connections.savedCard === card.id" class="connection-card__saved" role="status" data-test="connection-saved">
          <q-icon name="o_check" size="16px" />
          <span>{{ t('connections.saved') }}</span>
        </p>

        <div v-if="confirming === card.id" class="connection-card__confirm" role="alertdialog" data-test="connection-confirm">
          <span>{{ t('connections.confirmDisconnect') }}</span>
          <div class="connection-card__actions">
            <AppButton variant="quiet" :label="t('connections.confirmNo')" data-test="connection-confirm-no" @click="confirming = null" />
            <AppButton variant="danger" :label="t('connections.confirmYes')" data-test="connection-confirm-yes" @click="disconnect(card)" />
          </div>
        </div>
        <div v-else class="connection-card__actions">
          <AppButton
            v-if="cardHasShopValues(card, settings.items)"
            variant="quiet"
            :label="t('connections.disconnect')"
            :disabled="connections.pending[card.id] === true"
            data-test="connection-disconnect"
            @click="confirming = card.id"
          />
          <AppButton
            :label="t('connections.save')"
            :disabled="!connections.canSave(card.id)"
            :loading="connections.pending[card.id] === true"
            data-test="connection-save"
            @click="save(card)"
          />
        </div>

        <div v-if="card.id === 'telegram'" class="connection-card__howto" data-test="telegram-howto">
          <h3>{{ t('connections.telegram.howTo') }}</h3>
          <ol>
            <li>{{ t('connections.telegram.step1') }}</li>
            <li>{{ t('connections.telegram.step2') }}</li>
            <li>{{ t('connections.telegram.step3') }}</li>
          </ol>
        </div>

        <p v-if="card.flagNote" class="connection-card__note connection-card__note--flag" data-test="connection-flag-note">
          <q-icon name="o_toggle_on" size="16px" />
          <span>{{ t(`connections.flagNote.${card.id}`) }}</span>
          <router-link to="/admin/flags" class="connection-card__link">{{ t('connections.flagsLink') }}</router-link>
        </p>
      </section>
    </template>
  </q-page>
</template>

<style scoped>
.connections-page { padding: var(--space-4); display: flex; flex-direction: column; gap: var(--space-4); }
.connections-page__intro { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.connections-page__status, .connections-page__error { display: flex; align-items: center; gap: var(--space-2); margin: 0; }
.connections-page__status { color: var(--ink-2); }
.connections-page__error { color: var(--danger); flex-wrap: wrap; }
.connection-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  max-width: 640px;
  padding: var(--space-4);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
}
.connection-card__head { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
.connection-card__title { flex: 1; min-width: 0; margin: 0; font-size: var(--text-md); font-weight: 600; line-height: 1.3; }
.connection-card__state, .connection-card__note, .connection-card__error, .connection-card__saved {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-2);
  margin: 0;
  font-size: var(--text-sm);
  overflow-wrap: anywhere;
}
.connection-card__state { font-weight: 600; }
.connection-card__state--ok { color: var(--primary); }
.connection-card__state--pending { color: var(--info); }
.connection-card__state--error { color: var(--danger); }
.connection-card__state--off { color: var(--ink-2); }
.connection-card__note { color: var(--ink-2); font-size: var(--text-xs); }
.connection-card__note--flag { display: grid; grid-template-columns: auto 1fr; }
.connection-card__note--flag .connection-card__link { grid-column: 2; }
.connection-card__error { color: var(--danger); }
.connection-card__saved { color: var(--primary); }
.connection-card__link { display: inline-flex; align-items: center; min-height: var(--touch); color: var(--primary); font-weight: 600; }
.connection-field { display: flex; flex-direction: column; gap: var(--space-1); }
.connection-field__label { font-size: var(--text-xs); color: var(--ink-2); }
.connection-field__row { display: flex; align-items: center; gap: var(--space-2); }
.connection-field__row input {
  flex: 1;
  min-width: 0;
  min-height: var(--touch);
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-size: var(--text-sm);
}
.connection-card__confirm { display: flex; flex-direction: column; gap: var(--space-2); font-size: var(--text-sm); color: var(--ink); }
.connection-card__actions { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: var(--space-2); }
.connection-card__howto h3 { margin: 0 0 var(--space-1); font-size: var(--text-sm); font-weight: 600; }
.connection-card__howto ol { margin: 0; padding-left: var(--space-5); font-size: var(--text-sm); color: var(--ink-2); display: flex; flex-direction: column; gap: var(--space-1); }
</style>
