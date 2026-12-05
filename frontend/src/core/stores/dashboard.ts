import { defineStore } from 'pinia'
import { dashboardApi, type DashboardApi, type DashboardItemsReport, type DashboardMetric, type DashboardRange, type DashboardSummary } from '../api/dashboard'
import { errorCodeOf } from '../i18n/errors'

export type DashboardLoadState = 'idle' | 'loading' | 'ready' | 'error'

export const useDashboardStore = defineStore('dashboard', {
  state: () => ({
    range: 'today' as DashboardRange,
    summary: null as DashboardSummary | null,
    state: 'idle' as DashboardLoadState,
    errorCode: null as string | null,
    seq: 0
  }),
  actions: {
    async load(client: DashboardApi = dashboardApi()) {
      const seq = this.seq + 1
      this.seq = seq
      const range = this.range
      this.state = 'loading'
      this.errorCode = null
      try {
        const summary = await client.summary(range)
        if (seq !== this.seq) return
        this.summary = summary
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.seq) return
        this.summary = null
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    resetForSession() {
      const seq = this.seq + 1
      this.$reset()
      this.seq = seq
    },
    setRange(range: DashboardRange, client?: DashboardApi) {
      this.range = range
      return this.load(client)
    }
  }
})

export const useDashboardItemsStore = defineStore('dashboardItems', {
  state: () => ({
    metric: null as DashboardMetric | null,
    range: 'today' as DashboardRange,
    report: null as DashboardItemsReport | null,
    state: 'idle' as DashboardLoadState,
    errorCode: null as string | null,
    seq: 0
  }),
  actions: {
    async load(metric: DashboardMetric, range: DashboardRange, client: DashboardApi = dashboardApi()) {
      const seq = this.seq + 1
      this.seq = seq
      this.metric = metric
      this.range = range
      this.report = null
      this.state = 'loading'
      this.errorCode = null
      try {
        const report = await client.items(metric, range)
        if (seq !== this.seq) return
        this.report = report
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.seq) return
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    resetForSession() {
      const seq = this.seq + 1
      this.$reset()
      this.seq = seq
    }
  }
})
