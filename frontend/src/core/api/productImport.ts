import { api, type ApiClient } from './client'

export interface ImportRowError {
  row: number
  column: string | null
  code: string
}

export interface ImportReport {
  commit: boolean
  rows: number
  create: number
  update: number
  opening_lines: number
  categories_created: number
  errors: ImportRowError[]
}

export const importTemplateUrl = '/api/admin/products/import/template'

function isRowError(value: unknown): value is ImportRowError {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  return typeof record.row === 'number' && typeof record.code === 'string' && (record.column === null || typeof record.column === 'string')
}

export function reportFromBody(body: unknown): ImportReport | null {
  if (typeof body !== 'object' || body === null) return null
  const record = body as Record<string, unknown>
  const counts = ['rows', 'create', 'update', 'opening_lines', 'categories_created'] as const
  if (!counts.every((key) => typeof record[key] === 'number')) return null
  if (!Array.isArray(record.errors) || !record.errors.every(isRowError)) return null
  return {
    commit: record.commit === true,
    rows: record.rows as number,
    create: record.create as number,
    update: record.update as number,
    opening_lines: record.opening_lines as number,
    categories_created: record.categories_created as number,
    errors: record.errors
  }
}

export function productImportApi(client: ApiClient = api) {
  return {
    run: (file: File, commit: boolean) => {
      const body = new FormData()
      body.append('file', file, file.name)
      return client.request<ImportReport>(`/admin/products/import?commit=${commit ? 'true' : 'false'}`, { method: 'POST', body })
    }
  }
}

export type ProductImportApi = ReturnType<typeof productImportApi>
