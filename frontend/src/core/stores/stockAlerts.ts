import { defineStore } from 'pinia'
import { stockAlertsApi, type ExpiringAlert, type LowStockAlert, type StockAlertRun, type StockAlertsApi } from '../api/stockAlerts'
import { alertPollAttempts, alertPollIntervalMs } from '../domain/stockAlerts'
import { errorCodeOf } from '../i18n/errors'

export type AlertsLoadState = 'idle' | 'loading' | 'ready' | 'error'
export type RunResult = 'queued' | 'alreadyQueued' | 'failed' | null

let pollTimer: ReturnType<typeof setTimeout> | null = null

export const useStockAlertsStore = defineStore('stockAlerts', {
  state: () => ({
    run: null as StockAlertRun | null,
    low: [] as LowStockAlert[],
    expiring: [] as ExpiringAlert[],
    state: 'idle' as AlertsLoadState,
    errorCode: null as string | null,
    running: false,
    runResult: null as RunResult,
    pollsLeft: 0
  }),
  actions: {
    async load(client: StockAlertsApi = stockAlertsApi(), quiet = false) {
      if (!quiet) {
        this.state = 'loading'
        this.errorCode = null
      }
      try {
        const data = await client.get()
        this.run = data.run
        this.low = data.low
        this.expiring = data.expiring
        this.state = 'ready'
        this.errorCode = null
      } catch (error) {
        if (quiet) return
        this.run = null
        this.low = []
        this.expiring = []
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    async runNow(client: StockAlertsApi = stockAlertsApi()) {
      if (this.running) return
      this.running = true
      this.runResult = null
      try {
        const result = await client.run()
        this.runResult = result.queued ? 'queued' : 'alreadyQueued'
        this.startPolling(client)
      } catch {
        this.runResult = 'failed'
      } finally {
        this.running = false
      }
    },
    startPolling(client: StockAlertsApi = stockAlertsApi()) {
      this.stopPolling()
      this.pollsLeft = alertPollAttempts
      const startedRunId = this.run?.id ?? null
      const tick = () => {
        pollTimer = setTimeout(() => {
          pollTimer = null
          this.pollsLeft -= 1
          void this.load(client, true).then(() => {
            if (pollTimer !== null || this.pollsLeft <= 0) return
            if ((this.run?.id ?? null) !== startedRunId) {
              this.pollsLeft = 0
              this.runResult = null
              return
            }
            tick()
          })
        }, alertPollIntervalMs)
      }
      tick()
    },
    stopPolling() {
      if (pollTimer !== null) clearTimeout(pollTimer)
      pollTimer = null
      this.pollsLeft = 0
    }
  }
})
