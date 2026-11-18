<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import LocaleSwitch from '../base/LocaleSwitch.vue'
import SignOutButton from '../base/SignOutButton.vue'
import { useSurfaceLocale } from '../base/surfaceLocale'

useSurfaceLocale('admin')
const { t } = useI18n()
const title = computed(() => t('layout.title', { app: t('app.name'), section: t('admin.title') }))
</script>

<template>
  <q-layout view="hHh lpR fFf">
    <q-header class="bg-primary text-white">
      <q-toolbar>
        <q-toolbar-title data-test="layout-title">{{ title }}</q-toolbar-title>
        <LocaleSwitch />
        <SignOutButton class="q-ml-sm" />
      </q-toolbar>
    </q-header>
    <q-page-container>
      <router-view />
    </q-page-container>
  </q-layout>
</template>
