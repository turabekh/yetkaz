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

export const roles = ['owner', 'admin', 'operator', 'picker', 'courier', 'cashier'] as const
export type Role = (typeof roles)[number]

export interface Me {
  id: string
  store_id: string
  username: string
  roles: string[]
  locale: string
}

export interface LoginInput {
  username: string
  password: string
}
