<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import ImpersonationBanner from '../base/ImpersonationBanner.vue'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'

useSurfaceLocale('customer')
const { t } = useI18n()
const title = computed(() => t('layout.title', { app: t('app.name'), section: t('customer.title') }))
</script>

<template>
  <q-layout view="hHh lpR fFf">
    <q-header class="bg-primary text-white">
      <ImpersonationBanner />
      <q-toolbar>
        <q-toolbar-title data-test="layout-title">{{ title }}</q-toolbar-title>
        <LocaleSwitch />
      </q-toolbar>
    </q-header>
    <q-page-container>
      <router-view />
    </q-page-container>
  </q-layout>
</template>
