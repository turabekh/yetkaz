<script setup lang="ts">
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
</script>

<template>
  <section class="platform-page" data-test="platform-not-here">
    <h1 class="platform-page__title">{{ t('platform.notHere.title') }}</h1>
    <p class="platform-muted">{{ t('platform.notHere.text') }}</p>
  </section>
</template>

<style scoped src="./platform.css"></style>
