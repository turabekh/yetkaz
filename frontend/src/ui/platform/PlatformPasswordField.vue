<script setup lang="ts">
import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { generateOwnerPassword } from '../../core/domain/shopSlug'

const model = defineModel<string>({ required: true })
const props = withDefaults(
  defineProps<{ id: string; label: string; autocomplete: 'current-password' | 'new-password'; generate?: boolean; error?: string }>(),
  { generate: false, error: '' }
)
const { t } = useI18n()
const visible = ref(false)

function fill() {
  model.value = generateOwnerPassword()
  visible.value = true
}
</script>

<template>
  <div class="platform-field">
    <label class="platform-field__label" :for="props.id">{{ label }}</label>
    <span class="platform-field__row">
      <input
        :id="props.id"
        v-model="model"
        :data-test="props.id"
        class="platform-input"
        :type="visible ? 'text' : 'password'"
        :autocomplete="autocomplete"
        autocapitalize="none"
        spellcheck="false"
        @keydown.enter.prevent
      >
      <button
        type="button"
        :data-test="`${props.id}-toggle`"
        class="platform-icon-button"
        :aria-pressed="visible ? 'true' : 'false'"
        :aria-label="visible ? t('platform.password.hide') : t('platform.password.show')"
        @click="visible = !visible"
      >
        <q-icon :name="visible ? 'visibility_off' : 'visibility'" size="24px" />
      </button>
      <button
        v-if="generate"
        type="button"
        :data-test="`${props.id}-generate`"
        class="platform-icon-button"
        :aria-label="t('platform.password.generate')"
        @click="fill"
      >
        <q-icon name="autorenew" size="24px" />
      </button>
    </span>
    <span v-if="error" :data-test="`${props.id}-error`" class="platform-field__error" role="alert">{{ error }}</span>
  </div>
</template>

<style scoped src="./platform.css"></style>
