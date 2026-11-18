import { defineStore } from 'pinia'
import { ApiError } from '../api/client'
import { productImportApi, reportFromBody, type ImportReport, type ProductImportApi } from '../api/productImport'

export type ImportPhase = 'idle' | 'checking' | 'checked' | 'importing' | 'imported'

export const useProductImportStore = defineStore('productImport', {
  state: () => ({
    file: null as File | null,
    phase: 'idle' as ImportPhase,
    report: null as ImportReport | null,
    errorCode: null as string | null
  }),
  getters: {
    pending: (state) => state.phase === 'checking' || state.phase === 'importing',
    canImport: (state) => state.phase === 'checked' && state.file !== null && state.report !== null && state.report.errors.length === 0
  },
  actions: {
    select(file: File | null) {
      this.file = file
      this.phase = 'idle'
      this.report = null
      this.errorCode = null
    },
    async check(client: ProductImportApi = productImportApi()) {
      const file = this.file
      if (!file || this.pending) return
      this.phase = 'checking'
      this.report = null
      this.errorCode = null
      try {
        const report = await client.run(file, false)
        if (this.file !== file) return
        this.report = report
      } catch (error) {
        if (this.file !== file) return
        this.applyError(error)
      }
      this.phase = 'checked'
    },
    async commit(client: ProductImportApi = productImportApi()) {
      const file = this.file
      if (!file || !this.canImport) return
      this.phase = 'importing'
      this.errorCode = null
      try {
        const report = await client.run(file, true)
        if (this.file !== file) return
        this.report = report
        this.phase = 'imported'
      } catch (error) {
        if (this.file !== file) return
        this.report = null
        this.applyError(error)
        this.phase = 'checked'
      }
    },
    applyError(error: unknown) {
      const code = error instanceof ApiError ? error.code : 'unknown'
      const report = error instanceof ApiError ? reportFromBody(error.body) : null
      this.report = report
      this.errorCode = report ? null : code
    },
    reset() {
      this.select(null)
    }
  }
})
