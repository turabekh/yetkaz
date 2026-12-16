<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import AdminPageHeader from '../AdminPageHeader.vue'
import AppButton from '../../base/AppButton.vue'
import EmptyState from '../../base/EmptyState.vue'
import { brandApi, type AdminBrand } from '../../../core/api/brand'
import { ApiError } from '../../../core/api/errors'
import { brandInitial, normalizeHex, previewColors, readableWithWhite } from '../../../core/domain/brand'
import { brandLogoMaxBytes, brandLogoTypes, brandPresets, brandShortNameMax, defaultBrandColor } from '../../../core/domain/brandPresets'
import { translateError, translateFieldErrors } from '../../../core/i18n/errors'
import { useBrandStore } from '../../../core/stores/brand'

const { t } = useI18n()
const store = useBrandStore()
const state = ref<'loading' | 'ready' | 'error'>('loading')
const form = reactive({ name: '', short_name: '', tagline_uz: '', tagline_ru: '' })
const color = ref(defaultBrandColor)
const hexText = ref(defaultBrandColor)
const logoUrl = ref<string | null>(null)
const logoUploaded = ref(false)
const pending = ref(false)
const logoPending = ref(false)
const confirmRemove = ref(false)
const fieldErrors = ref<Record<string, string>>({})
const errorText = ref('')
const logoError = ref('')
const note = ref('')
const fileInput = ref<HTMLInputElement | null>(null)
const accept = brandLogoTypes.join(',')
let seq = 0

const hexValid = computed(() => normalizeHex(hexText.value) !== null)
const readable = computed(() => readableWithWhite(color.value))
const canSave = computed(() => hexValid.value && readable.value && !pending.value)
const previewVars = computed(() => {
  const colors = previewColors(color.value)
  return { '--primary': colors.primary, '--primary-press': colors.primary_press, '--primary-tint': colors.primary_tint, '--q-primary': colors.primary }
})
const initial = computed(() => brandInitial(form.name))

function fill(brand: AdminBrand, withFields: boolean) {
  if (withFields) {
    form.name = brand.name
    form.short_name = brand.short_name
    form.tagline_uz = brand.tagline_uz
    form.tagline_ru = brand.tagline_ru
    setColor(brand.colors.primary)
  }
  logoUrl.value = brand.logo?.s192 ?? null
  logoUploaded.value = brand.logo_uploaded
  store.apply(brand)
}

function setColor(value: string) {
  const hex = normalizeHex(value)
  if (!hex) return
  color.value = hex
  hexText.value = hex
}

function onHexInput(event: Event) {
  hexText.value = (event.target as HTMLInputElement).value
  const hex = normalizeHex(hexText.value)
  if (hex) color.value = hex
}

async function load() {
  const mine = ++seq
  state.value = 'loading'
  try {
    const brand = await brandApi.adminBrand()
    if (mine !== seq) return
    fill(brand, true)
    state.value = 'ready'
  } catch {
    if (mine === seq) state.value = 'error'
  }
}

function fail(error: unknown) {
  if (error instanceof ApiError && error.fields) fieldErrors.value = translateFieldErrors(t, error.fields)
  else errorText.value = translateError(t, error)
}

async function save() {
  note.value = ''
  errorText.value = ''
  fieldErrors.value = {}
  const need: Record<string, string> = {}
  if (!form.name.trim()) need.name = t('brand.need.name')
  if (!form.short_name.trim()) need.short_name = t('brand.need.short_name')
  if (Object.keys(need).length > 0) {
    fieldErrors.value = need
    return
  }
  if (!canSave.value) return
  pending.value = true
  try {
    fill(await brandApi.save({ name: form.name.trim(), short_name: form.short_name.trim(), tagline_uz: form.tagline_uz.trim(), tagline_ru: form.tagline_ru.trim(), primary_color: color.value }), true)
    note.value = t('brand.saved')
  } catch (error) {
    fail(error)
  } finally {
    pending.value = false
  }
}

async function onFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  logoError.value = ''
  note.value = ''
  if (!brandLogoTypes.includes(file.type)) {
    logoError.value = t('brand.logoType')
    return
  }
  if (file.size > brandLogoMaxBytes) {
    logoError.value = t('brand.logoTooBig')
    return
  }
  logoPending.value = true
  try {
    fill(await brandApi.uploadLogo(file), false)
    note.value = t('brand.logoSaved')
  } catch (error) {
    logoError.value = error instanceof ApiError && error.fields?.file ? translateFieldErrors(t, error.fields).file ?? '' : translateError(t, error)
  } finally {
    logoPending.value = false
  }
}

async function removeLogo() {
  confirmRemove.value = false
  logoError.value = ''
  logoPending.value = true
  try {
    fill(await brandApi.removeLogo(), false)
    note.value = t('brand.logoRemoved')
  } catch (error) {
    logoError.value = translateError(t, error)
  } finally {
    logoPending.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <q-page class="branding">
    <AdminPageHeader :title="t('brand.title')" />
    <p class="branding__intro">{{ t('brand.intro') }}</p>
    <p v-if="state === 'loading'" class="branding__state" role="status" data-test="brand-loading">{{ t('brand.loading') }}</p>
    <EmptyState v-else-if="state === 'error'" icon="o_error_outline" :text="t('brand.loadError')" :action-label="t('brand.retry')" data-test="brand-load-error" @action="load" />
    <div v-else class="branding__body">
      <section class="branding__card">
        <label class="branding__field">
          <span class="branding__label">{{ t('brand.name') }}</span>
          <input v-model="form.name" type="text" maxlength="80" class="branding__input" data-test="brand-name" @keydown.enter.prevent>
          <span v-if="fieldErrors.name" class="branding__error" role="alert" data-test="brand-error-name"><q-icon name="o_error_outline" size="16px" />{{ fieldErrors.name }}</span>
        </label>
        <label class="branding__field">
          <span class="branding__label">{{ t('brand.shortName') }}<span class="branding__counter" data-test="brand-short-counter">{{ t('brand.counter', { n: form.short_name.length, max: brandShortNameMax }) }}</span></span>
          <input v-model="form.short_name" type="text" :maxlength="brandShortNameMax" class="branding__input" data-test="brand-short-name" @keydown.enter.prevent>
          <span class="branding__hint">{{ t('brand.shortNameHint') }}</span>
          <span v-if="fieldErrors.short_name" class="branding__error" role="alert" data-test="brand-error-short_name"><q-icon name="o_error_outline" size="16px" />{{ fieldErrors.short_name }}</span>
        </label>
        <label class="branding__field">
          <span class="branding__label">{{ t('brand.taglineUz') }}</span>
          <input v-model="form.tagline_uz" type="text" maxlength="120" class="branding__input" data-test="brand-tagline-uz" @keydown.enter.prevent>
          <span v-if="fieldErrors.tagline_uz" class="branding__error" role="alert" data-test="brand-error-tagline_uz"><q-icon name="o_error_outline" size="16px" />{{ fieldErrors.tagline_uz }}</span>
        </label>
        <label class="branding__field">
          <span class="branding__label">{{ t('brand.taglineRu') }}</span>
          <input v-model="form.tagline_ru" type="text" maxlength="120" class="branding__input" data-test="brand-tagline-ru" @keydown.enter.prevent>
          <span v-if="fieldErrors.tagline_ru" class="branding__error" role="alert" data-test="brand-error-tagline_ru"><q-icon name="o_error_outline" size="16px" />{{ fieldErrors.tagline_ru }}</span>
        </label>
      </section>

      <section class="branding__card">
        <h2 class="branding__heading">{{ t('brand.color') }}</h2>
        <div class="branding__swatches" role="group" :aria-label="t('brand.presets')">
          <button
            v-for="preset in brandPresets"
            :key="preset"
            type="button"
            class="branding__swatch"
            :class="{ 'branding__swatch--on': preset === color }"
            :style="{ background: preset }"
            :aria-label="t('brand.preset', { hex: preset })"
            :aria-pressed="preset === color"
            data-test="brand-preset"
            @click="setColor(preset)"
          >
            <q-icon v-if="preset === color" name="o_check" size="20px" />
          </button>
        </div>
        <div class="branding__color-row">
          <input type="color" class="branding__picker" :value="color.toLowerCase()" :aria-label="t('brand.picker')" data-test="brand-picker" @input="setColor(($event.target as HTMLInputElement).value)">
          <input type="text" class="branding__input branding__hex" maxlength="7" :value="hexText" :aria-label="t('brand.hex')" data-test="brand-hex" @input="onHexInput" @keydown.enter.prevent>
        </div>
        <p v-if="!hexValid" class="branding__error" role="alert" data-test="brand-hex-invalid"><q-icon name="o_error_outline" size="16px" />{{ t('brand.hexInvalid') }}</p>
        <p v-else-if="readable" class="branding__ok" data-test="brand-contrast-ok"><q-icon name="o_check_circle" size="16px" />{{ t('brand.contrastOk') }}</p>
        <p v-else class="branding__error" role="alert" data-test="brand-contrast-bad"><q-icon name="o_error_outline" size="16px" />{{ t('brand.contrastBad') }}</p>
        <p v-if="fieldErrors.primary_color" class="branding__error" role="alert" data-test="brand-error-primary_color"><q-icon name="o_error_outline" size="16px" />{{ fieldErrors.primary_color }}</p>
      </section>

      <section class="branding__card">
        <h2 class="branding__heading">{{ t('brand.logo') }}</h2>
        <div class="branding__logo-row">
          <img v-if="logoUrl" :src="logoUrl" :alt="t('brand.logoAlt')" class="branding__logo" data-test="brand-logo-preview">
          <span v-else class="branding__logo branding__logo--empty" data-test="brand-logo-placeholder">{{ initial }}</span>
          <div class="branding__logo-actions">
            <input ref="fileInput" type="file" class="branding__file" :accept="accept" data-test="brand-logo-input" @change="onFile">
            <AppButton variant="secondary" icon="o_upload" :label="t('brand.upload')" :loading="logoPending" :disabled="logoPending" data-test="brand-logo-upload" @click="fileInput?.click()" />
            <AppButton v-if="logoUploaded" variant="quiet" icon="o_delete" :label="t('brand.remove')" :disabled="logoPending" data-test="brand-logo-remove" @click="confirmRemove = true" />
          </div>
        </div>
        <p class="branding__hint">{{ t('brand.logoHint') }}</p>
        <p v-if="logoError" class="branding__error" role="alert" data-test="brand-logo-error"><q-icon name="o_error_outline" size="16px" />{{ logoError }}</p>
        <div v-if="confirmRemove" class="branding__confirm" role="alertdialog" :aria-label="t('brand.removeTitle')" data-test="brand-remove-confirm">
          <strong>{{ t('brand.removeTitle') }}</strong>
          <span>{{ t('brand.removeText') }}</span>
          <div class="branding__confirm-actions">
            <AppButton variant="quiet" :label="t('brand.cancel')" data-test="brand-remove-cancel" @click="confirmRemove = false" />
            <AppButton variant="danger" :label="t('brand.removeYes')" data-test="brand-remove-yes" @click="removeLogo" />
          </div>
        </div>
      </section>

      <section class="branding__card">
        <h2 class="branding__heading">{{ t('brand.preview') }}</h2>
        <div class="branding__preview" :style="previewVars" data-test="brand-preview">
          <div class="branding__preview-bar">
            <img v-if="logoUrl" :src="logoUrl" alt="" class="branding__preview-logo">
            <span v-else class="branding__preview-logo branding__preview-logo--empty">{{ initial }}</span>
            <span class="branding__preview-name" data-test="brand-preview-name">{{ form.name }}</span>
          </div>
          <div class="branding__preview-body">
            <span class="branding__preview-button">{{ t('brand.previewButton') }}</span>
            <span class="branding__preview-chip">{{ t('brand.previewChip') }}</span>
          </div>
        </div>
      </section>

      <div class="branding__bar">
        <p v-if="note" class="branding__ok" role="status" data-test="brand-note"><q-icon name="o_check_circle" size="16px" />{{ note }}</p>
        <p v-if="errorText" class="branding__error" role="alert" data-test="brand-error"><q-icon name="o_error_outline" size="16px" />{{ errorText }}</p>
        <AppButton block :label="t('brand.save')" :loading="pending" :disabled="!canSave" data-test="brand-save" @click="save" />
      </div>
    </div>
  </q-page>
</template>

<style scoped>
.branding { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); max-width: 640px; }
.branding__intro, .branding__state, .branding__hint { margin: 0; font-size: var(--text-sm); color: var(--ink-2); }
.branding__body { display: flex; flex-direction: column; gap: var(--space-3); }
.branding__card { display: flex; flex-direction: column; gap: var(--space-3); padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-md); background: var(--surface); }
.branding__heading { margin: 0; font-size: var(--text-md); font-weight: 700; line-height: 1.3; }
.branding__field { display: flex; flex-direction: column; gap: var(--space-1); }
.branding__label { display: flex; justify-content: space-between; gap: var(--space-2); font-size: var(--text-sm); font-weight: 600; color: var(--ink-2); }
.branding__counter { font-weight: 400; font-variant-numeric: tabular-nums; }
.branding__input { min-height: var(--touch); padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-sm); background: var(--surface); color: var(--ink); font: inherit; }
.branding__input:focus-visible, .branding__swatch:focus-visible, .branding__picker:focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
.branding__swatches { display: grid; grid-template-columns: repeat(5, var(--touch)); gap: var(--space-2); }
.branding__swatch { display: inline-flex; align-items: center; justify-content: center; width: var(--touch); height: var(--touch); padding: 0; border: 2px solid transparent; border-radius: var(--radius-pill); color: var(--ink-inverse); cursor: pointer; }
.branding__swatch--on { border-color: var(--ink); }
.branding__color-row { display: flex; align-items: center; gap: var(--space-2); }
.branding__picker { width: var(--touch); height: var(--touch); padding: 0; border: 1px solid var(--line-strong); border-radius: var(--radius-sm); background: var(--surface); cursor: pointer; }
.branding__hex { width: 140px; font-variant-numeric: tabular-nums; text-transform: uppercase; }
.branding__error, .branding__ok { display: flex; align-items: center; gap: var(--space-1); margin: 0; font-size: var(--text-sm); }
.branding__error { color: var(--danger); }
.branding__ok { color: var(--primary); }
.branding__logo-row { display: flex; align-items: center; gap: var(--space-3); flex-wrap: wrap; }
.branding__logo { width: 72px; height: 72px; border-radius: var(--radius-md); object-fit: cover; border: 1px solid var(--line); }
.branding__logo--empty, .branding__preview-logo--empty { display: inline-flex; align-items: center; justify-content: center; background: var(--primary-tint); color: var(--primary); font-weight: 700; }
.branding__logo--empty { font-size: var(--text-xl); }
.branding__logo-actions { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.branding__file { position: absolute; width: 1px; height: 1px; opacity: 0; pointer-events: none; }
.branding__confirm { display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-md); background: var(--surface-2); }
.branding__confirm-actions { display: flex; justify-content: flex-end; gap: var(--space-2); }
.branding__preview { border: 1px solid var(--line); border-radius: var(--radius-md); overflow: hidden; background: var(--ground); }
.branding__preview-bar { display: flex; align-items: center; gap: var(--space-2); min-height: 52px; padding: 0 var(--space-3); background: var(--primary); color: var(--ink-inverse); font-size: var(--text-lg); font-weight: 700; }
.branding__preview-logo { width: 32px; height: 32px; border-radius: var(--radius-sm); object-fit: cover; flex: none; }
.branding__preview-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.branding__preview-body { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-4); }
.branding__preview-button { display: inline-flex; align-items: center; min-height: var(--touch); padding: 0 var(--space-4); border-radius: var(--radius-md); background: var(--primary); color: var(--ink-inverse); font-weight: 600; }
.branding__preview-chip { display: inline-flex; align-items: center; min-height: 28px; padding: 0 var(--space-3); border-radius: var(--radius-pill); background: var(--primary-tint); color: var(--primary); font-size: var(--text-sm); font-weight: 600; }
.branding__bar { position: sticky; bottom: 0; display: flex; flex-direction: column; gap: var(--space-2); padding: var(--space-3) 0; background: var(--ground); }
</style>
