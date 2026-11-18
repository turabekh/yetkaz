export interface Health {
  status: string
  version: string
}

export type FieldErrors = Record<string, string>

export interface ApiErrorBody {
  code: string
  message: string
  fields: FieldErrors | null
}
