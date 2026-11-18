<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { DevSummary } from '../../../core/api/types'
import { formatAuditTime } from '../../../core/domain/audit'
import {
  ageParts,
  formatDuration,
  hardLimitSecs,
  limitPercent,
  outcomeLook,
  phasePercent,
  recentRuns,
  runningRun,
  secondsSince
} from '../../../core/domain/dev'
import AppCard from '../../base/AppCard.vue'
import DataTable, { type DataColumn } from '../../base/DataTable.vue'
import EmptyState from '../../base/EmptyState.vue'
import StatusPill from '../../base/StatusPill.vue'

const props = defineProps<{ summary: DevSummary }>()
const { t, locale } = useI18n()

const historyColumns = computed<DataColumn[]>(() => [
  { key: 'id', label: t('dev.col.id') },
  { key: 'title', label: t('dev.col.title') },
  { key: 'finished', label: t('dev.col.finishedAt') },
  { key: 'duration', label: t('dev.col.duration'), numeric: true },
  { key: 'commit', label: t('dev.col.commit') }
])

const runColumns = computed<DataColumn[]>(() => [
  { key: 'started', label: t('dev.col.started') },
  { key: 'type', label: t('dev.col.type') },
  { key: 'duration', label: t('dev.col.duration'), numeric: true },
  { key: 'calls', label: t('dev.col.calls'), numeric: true },
  { key: 'outcome', label: t('dev.col.outcome') }
])

const limit = computed(() => hardLimitSecs(props.summary.config))
const running = computed(() => runningRun(props.summary.runs))
const lastRuns = computed(() => recentRuns(props.summary.runs))
const askedIds = computed(() => new Set(props.summary.questions.map((question) => question.id)))

const parkedAgo = computed(() => {
  const now = Date.now()
  const byFeature = new Map<string, string>()
  for (const feature of props.summary.blocked) {
    const secs = secondsSince(feature.blocked_at, now)
    if (secs === null) continue
    const age = ageParts(secs)
    byFeature.set(feature.id, t('dev.parkedAgo', { age: t(age.key, { count: age.count }) }))
  }
  return byFeature
})

function timeOf(iso: string | null): string {
  return iso ? formatAuditTime(iso, locale.value) : '–'
}
</script>

<template>
  <div class="dev-progress" data-test="dev-progress">
    <AppCard>
      <h2 class="dev-section__title">{{ t('dev.phases') }}</h2>
      <p class="dev-section__sub">{{ t('dev.featuresDone', { done: summary.done, total: summary.total }) }}</p>
      <ul class="dev-phases">
        <li v-for="phase in summary.phases" :key="phase.id" class="dev-phases__row" data-test="phase-row">
          <div class="dev-phases__label">
            <span>{{ phase.id }} · {{ phase.name }}</span>
            <span>{{ t('dev.phaseCounts', { done: phase.done, total: phase.total, inProgress: phase.in_progress, blocked: phase.blocked }) }}</span>
          </div>
          <div class="dev-phases__bar" role="progressbar" :aria-valuenow="phasePercent(phase)" aria-valuemin="0" aria-valuemax="100">
            <div class="dev-phases__fill" :style="{ width: `${phasePercent(phase)}%` }" />
          </div>
        </li>
      </ul>
    </AppCard>

    <AppCard data-test="dev-questions">
      <h2 class="dev-section__title">{{ t('dev.questions', { count: summary.questions.length }) }}</h2>
      <p v-if="summary.questions.length === 0" class="dev-section__sub">{{ t('dev.noQuestions') }}</p>
      <div v-for="question in summary.questions" :key="question.id" class="dev-question" data-test="inbox-question">
        <strong>{{ question.id }} · {{ question.title }}</strong>
        <p>{{ question.text }}</p>
        <template v-if="question.feature_id">
          <p v-if="parkedAgo.get(question.feature_id)" class="dev-question__meta" data-test="parked-ago">{{ parkedAgo.get(question.feature_id) }}</p>
          <p class="dev-question__meta">{{ t('dev.unblockHint') }}</p>
          <code class="dev-command" data-test="unblock-command">{{ t('dev.unblockCommand', { id: question.feature_id }) }}</code>
        </template>
      </div>
    </AppCard>

    <AppCard data-test="dev-current" class="dev-progress__wide">
      <div class="dev-current">
        <div class="dev-current__main">
          <h2 class="dev-section__title">{{ t('dev.inProgress') }}</h2>
          <template v-if="summary.current">
            <p class="dev-current__name">{{ summary.current.id }} {{ summary.current.title }}</p>
            <ul class="dev-checklist">
              <li v-for="(line, index) in summary.current.acceptance" :key="index" data-test="acceptance-line">
                <q-icon :name="line.done ? 'o_check_box' : 'o_check_box_outline_blank'" size="20px" />
                <span class="dev-checklist__word">{{ line.done ? t('dev.acceptanceDone') : t('dev.acceptanceOpen') }}</span>
                <span>{{ line.text }}</span>
              </li>
            </ul>
            <p class="dev-section__sub"><strong>{{ t('dev.nextStep') }}:</strong> {{ summary.current.next_step }}</p>
          </template>
          <p v-else class="dev-section__sub">{{ t('dev.noCurrent') }}</p>
        </div>
        <div class="dev-running" data-test="dev-running">
          <p class="dev-running__label">{{ t('dev.runningNow') }}</p>
          <template v-if="running">
            <p class="dev-running__type">{{ running.type }}</p>
            <p class="dev-running__time">
              <span data-test="running-elapsed">{{ formatDuration(running.secs) }}</span>
              <span class="dev-running__limit">{{ t('dev.ofLimit', { limit: formatDuration(limit) }) }}</span>
            </p>
            <div class="dev-running__bar" role="progressbar" :aria-valuenow="limitPercent(running.secs, limit)" aria-valuemin="0" aria-valuemax="100">
              <div class="dev-running__fill" :style="{ width: `${limitPercent(running.secs, limit)}%` }" />
            </div>
            <p class="dev-section__sub" data-test="running-meta">
              <span v-if="running.calls !== null">{{ t('dev.runCalls', { count: running.calls }) }} · </span>
              <span>{{ t('dev.runStarted', { time: timeOf(running.started_at) }) }}</span>
            </p>
          </template>
          <p v-else class="dev-section__sub">{{ t('dev.noRunning') }}</p>
        </div>
      </div>
    </AppCard>

    <AppCard data-test="dev-blocked">
      <h2 class="dev-section__title">{{ t('dev.blocked') }}</h2>
      <p v-if="summary.blocked.length === 0" class="dev-section__sub">{{ t('dev.noBlocked') }}</p>
      <div v-for="feature in summary.blocked" :key="feature.id" class="dev-blocked" data-test="blocked-feature">
        <StatusPill tone="attention" icon="o_pause_circle" :label="`${feature.id} ${feature.title}`" />
        <p v-if="parkedAgo.get(feature.id)" class="dev-question__meta">{{ parkedAgo.get(feature.id) }}</p>
        <p v-for="question in feature.questions" :key="question.id" class="dev-question">
          {{ question.id }} · {{ askedIds.has(question.id) ? t('dev.seeNeedsYou') : question.text }}
        </p>
      </div>
    </AppCard>

    <section class="dev-section">
      <h2 class="dev-section__title">{{ t('dev.runs') }}</h2>
      <EmptyState v-if="lastRuns.length === 0" :text="t('dev.noRuns')" icon="o_smart_toy" />
      <DataTable v-else :columns="runColumns" :rows="lastRuns" data-test="recent-runs">
        <template #cell-started="{ row }">{{ timeOf(row.started_at) }}</template>
        <template #cell-type="{ row }">{{ row.type }}</template>
        <template #cell-duration="{ row }">{{ formatDuration(row.secs) }}</template>
        <template #cell-calls="{ row }">{{ row.calls ?? '–' }}</template>
        <template #cell-outcome="{ row }">
          <StatusPill :tone="outcomeLook(row.outcome).tone" :icon="outcomeLook(row.outcome).icon" :label="t(`dev.outcome.${row.outcome}`)" />
        </template>
      </DataTable>
    </section>

    <section class="dev-section">
      <h2 class="dev-section__title">{{ t('dev.history') }}</h2>
      <EmptyState v-if="summary.history.length === 0" :text="t('dev.noHistory')" icon="o_history" />
      <DataTable v-else :columns="historyColumns" :rows="summary.history" data-test="history-table">
        <template #cell-id="{ row }">{{ row.id }}</template>
        <template #cell-title="{ row }">{{ row.title }}</template>
        <template #cell-finished="{ row }">{{ timeOf(row.finished_at) }}</template>
        <template #cell-duration="{ row }">{{ formatDuration(row.duration_secs) }}</template>
        <template #cell-commit="{ row }"><code>{{ row.commit ?? '–' }}</code></template>
      </DataTable>
    </section>
  </div>
</template>

<style scoped>
.dev-progress { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(320px, 100%), 1fr)); gap: var(--space-4); }
.dev-progress > .dev-section, .dev-progress > .dev-progress__wide { grid-column: 1 / -1; }
.dev-section { min-width: 0; }
.dev-section__title { margin: 0 0 var(--space-2); font-size: var(--text-lg); }
.dev-section__sub { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.dev-phases { list-style: none; margin: var(--space-3) 0 0; padding: 0; display: flex; flex-direction: column; gap: var(--space-3); }
.dev-phases__label { display: flex; justify-content: space-between; gap: var(--space-2); font-size: var(--text-sm); }
.dev-phases__bar, .dev-running__bar { height: 8px; border-radius: var(--radius-pill); background: var(--surface-2); overflow: hidden; margin-top: var(--space-1); }
.dev-phases__fill { height: 100%; background: var(--primary); }
.dev-running__fill { height: 100%; background: var(--info); }
.dev-current { display: flex; flex-wrap: wrap; gap: var(--space-4); }
.dev-current__main { flex: 2 1 280px; min-width: 0; }
.dev-current__name { margin: 0 0 var(--space-2); font-weight: 600; }
.dev-running { flex: 1 1 200px; min-width: 0; display: flex; flex-direction: column; gap: var(--space-1); border-left: 1px solid var(--line); padding-left: var(--space-4); }
.dev-running p { margin: 0; }
.dev-running__label { color: var(--ink-2); font-size: var(--text-sm); font-weight: 600; }
.dev-running__type { font-weight: 700; }
.dev-running__time { font-size: var(--text-xl); font-weight: 700; font-variant-numeric: tabular-nums; }
.dev-running__limit { margin-left: var(--space-1); color: var(--ink-2); font-size: var(--text-sm); }
.dev-checklist { list-style: none; margin: 0 0 var(--space-3); padding: 0; display: flex; flex-direction: column; gap: var(--space-2); font-size: var(--text-sm); }
.dev-checklist li { display: flex; align-items: flex-start; gap: var(--space-2); }
.dev-checklist__word { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
.dev-blocked { display: flex; flex-direction: column; gap: var(--space-1); margin-bottom: var(--space-3); }
.dev-question { margin: 0 0 var(--space-2); font-size: var(--text-sm); display: flex; flex-direction: column; gap: var(--space-1); }
.dev-question p { margin: 0; color: var(--ink-2); }
.dev-question__meta { margin: 0; color: var(--ink-2); font-size: var(--text-sm); }
.dev-command {
  display: block;
  padding: var(--space-2);
  border: 1px solid var(--line);
  border-radius: var(--radius-md);
  background: var(--surface);
  font-size: var(--text-xs);
  overflow-x: auto;
  white-space: nowrap;
}
</style>
