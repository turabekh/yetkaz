import { defineStore } from 'pinia'
import { reportsApi, type ReportData, type ReportKind, type ReportRange, type ReportsApi } from '../api/reports'
import type { DownloadedFile } from '../api/client'
import { isRangeValid, presetRange, type RangePreset } from '../domain/reportRange'
import { errorCodeOf } from '../i18n/errors'

export type LoadState = 'idle' | 'loading' | 'ready' | 'error'
export type ExportState = 'idle' | 'pending' | 'done' | 'error'

export const productPageSize = 100

export type SaveFile = (file: DownloadedFile, fallbackName: string) => void

export const useReportsStore = defineStore('reports', {
  state: () => ({
    kind: 'sales-by-day' as ReportKind,
    range: presetRange('last7'),
    preset: 'last7' as RangePreset | null,
    data: null as ReportData | null,
    state: 'idle' as LoadState,
    errorCode: null as string | null,
    seq: 0,
    loadingMore: false,
    moreFailed: false,
    exportState: 'idle' as ExportState,
    exportErrorCode: null as string | null
  }),
  getters: {
    rangeValid: (state) => isRangeValid(state.range),
    nextCursor: (state) => (state.data?.kind === 'sales-by-product' ? state.data.report.next_cursor : null)
  },
  actions: {
    async load(client: ReportsApi = reportsApi()) {
      const seq = this.seq + 1
      this.seq = seq
      this.moreFailed = false
      this.errorCode = null
      const kind = this.kind
      const range = { ...this.range }
      if (kind !== 'stock-valuation' && !isRangeValid(range)) {
        this.data = null
        this.state = 'idle'
        return
      }
      this.state = 'loading'
      try {
        const data = await fetchReport(client, kind, range)
        if (seq !== this.seq) return
        this.data = data
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.seq) return
        this.data = null
        this.errorCode = errorCodeOf(error)
        this.state = 'error'
      }
    },
    setKind(kind: ReportKind, client?: ReportsApi) {
      this.kind = kind
      this.data = null
      this.exportState = 'idle'
      return this.load(client)
    },
    setRange(range: ReportRange, client?: ReportsApi, preset: RangePreset | null = null) {
      this.preset = preset
      this.range = { ...range }
      this.exportState = 'idle'
      return this.load(client)
    },
    applyPreset(preset: RangePreset, client?: ReportsApi, now: Date = new Date()) {
      return this.setRange(presetRange(preset, now), client, preset)
    },
    async loadMore(client: ReportsApi = reportsApi()) {
      const data = this.data
      if (data?.kind !== 'sales-by-product' || data.report.next_cursor === null || this.loadingMore) return
      const seq = this.seq
      this.loadingMore = true
      this.moreFailed = false
      try {
        const page = await client.salesByProduct(data.report.range, productPageSize, data.report.next_cursor)
        if (seq !== this.seq || this.data?.kind !== 'sales-by-product') return
        this.data.report.items.push(...page.items)
        this.data.report.next_cursor = page.next_cursor
      } catch {
        if (seq === this.seq) this.moreFailed = true
      } finally {
        this.loadingMore = false
      }
    },
    async exportCsv(lang: string, save: SaveFile, client: ReportsApi = reportsApi()) {
      if (this.exportState === 'pending') return
      if (this.kind !== 'stock-valuation' && !isRangeValid(this.range)) return
      this.exportState = 'pending'
      this.exportErrorCode = null
      try {
        const file = await client.exportCsv(this.kind, this.range, lang)
        save(file, fallbackFilename(this.kind, this.range))
        this.exportState = 'done'
      } catch (error) {
        this.exportErrorCode = errorCodeOf(error)
        this.exportState = 'error'
      }
    }
  }
})

export function fallbackFilename(kind: ReportKind, range: ReportRange): string {
  return `yetkaz-${kind}-${range.from}-${range.to}.csv`
}

async function fetchReport(client: ReportsApi, kind: ReportKind, range: ReportRange): Promise<ReportData> {
  switch (kind) {
    case 'sales-by-day':
      return { kind, report: await client.salesByDay(range) }
    case 'sales-by-category':
      return { kind, report: await client.salesByCategory(range) }
    case 'sales-by-product':
      return { kind, report: await client.salesByProduct(range, productPageSize, null) }
    case 'top-sellers':
      return { kind, report: await client.topSellers(range) }
    case 'slow-movers':
      return { kind, report: await client.slowMovers(range) }
    case 'stock-valuation':
      return { kind, report: await client.stockValuation() }
  }
}
