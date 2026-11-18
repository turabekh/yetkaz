export interface Health {
  status: string
  version: string
}

export interface ApiErrorBody {
  code: string
  message?: string
}
