<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { DevSummary } from '../../../core/api/types'
import { configEntries } from '../../../core/domain/dev'
import AppCard from '../../base/AppCard.vue'

const props = defineProps<{ summary: DevSummary }>()
const { t } = useI18n()
const config = computed(() => configEntries(props.summary.config))
</script>

<template>
  <div class="dev-kit" data-test="dev-kit">
    <div v-if="summary.problems.length > 0" class="dev-kit__problems" role="alert" data-test="kit-problems">
      <q-icon name="o_warning" size="20px" />
      <div>
        <strong>{{ t('dev.problems') }}</strong>
        <ul>
          <li v-for="problem in summary.problems" :key="problem">{{ problem }}</li>
        </ul>
      </div>
    </div>

    <AppCard>
      <h2 class="dev-kit__title">{{ t('dev.config') }}</h2>
      <dl class="dev-kit__config" data-test="kit-config">
        <template v-for="entry in config" :key="entry.id">
          <dt><code>{{ entry.id }}</code></dt>
          <dd>{{ entry.value }}</dd>
        </template>
      </dl>
    </AppCard>

    <div class="dev-kit__grid">
      <AppCard>
        <h2 class="dev-kit__title">{{ t('dev.agents') }}</h2>
        <p v-if="summary.agents.length === 0" class="dev-kit__muted">{{ t('dev.none') }}</p>
        <dl class="dev-kit__list">
          <template v-for="agent in summary.agents" :key="agent.name">
            <dt data-test="kit-agent">{{ agent.name }}</dt>
            <dd>{{ agent.description }}</dd>
          </template>
        </dl>
      </AppCard>
      <AppCard>
        <h2 class="dev-kit__title">{{ t('dev.skills') }}</h2>
        <p v-if="summary.skills.length === 0" class="dev-kit__muted">{{ t('dev.none') }}</p>
        <dl class="dev-kit__list">
          <template v-for="skill in summary.skills" :key="skill.name">
            <dt data-test="kit-skill">{{ skill.name }}</dt>
            <dd>{{ skill.description }}</dd>
          </template>
        </dl>
      </AppCard>
    </div>

    <AppCard>
      <h2 class="dev-kit__title">{{ t('dev.learnings') }}</h2>
      <p v-if="summary.learnings.length === 0" class="dev-kit__muted">{{ t('dev.none') }}</p>
      <section v-for="section in summary.learnings" :key="section.title" data-test="kit-learning">
        <h3 class="dev-kit__sub">{{ section.title }}</h3>
        <ul>
          <li v-for="(item, index) in section.items" :key="index">{{ item }}</li>
        </ul>
      </section>
    </AppCard>

    <AppCard>
      <h2 class="dev-kit__title">{{ t('dev.changelog') }}</h2>
      <p v-if="summary.changelog.length === 0" class="dev-kit__muted">{{ t('dev.none') }}</p>
      <ul data-test="kit-changelog">
        <li v-for="(line, index) in summary.changelog" :key="index">{{ line }}</li>
      </ul>
    </AppCard>
  </div>
</template>

<style scoped>
.dev-kit { display: flex; flex-direction: column; gap: var(--space-4); font-size: var(--text-sm); }
.dev-kit__problems {
  display: flex;
  gap: var(--space-2);
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--attention-tint);
  color: var(--attention);
}
.dev-kit__problems ul { margin: var(--space-1) 0 0; padding-left: var(--space-4); }
.dev-kit__grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr)); gap: var(--space-4); }
.dev-kit__title { margin: 0 0 var(--space-2); font-size: var(--text-lg); }
.dev-kit__sub { margin: var(--space-2) 0 var(--space-1); font-size: var(--text-md); }
.dev-kit__muted { margin: 0; color: var(--ink-2); }
.dev-kit__config { display: grid; grid-template-columns: max-content 1fr; gap: var(--space-1) var(--space-3); margin: 0; }
.dev-kit__config dd, .dev-kit__list dd { margin: 0; color: var(--ink-2); }
.dev-kit__list { margin: 0; display: flex; flex-direction: column; gap: var(--space-1); }
.dev-kit__list dt { font-weight: 600; }
</style>
