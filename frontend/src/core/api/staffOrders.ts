import { api, type ApiClient } from './client'

export interface NewStaffOrder {
  id: string
  number: number
  created_at: string
}

export interface NewStaffOrders {
  count: number
  orders: NewStaffOrder[]
}

export function staffOrdersApi(client: ApiClient = api) {
  return {
    newOrders: () => client.request<NewStaffOrders>('/staff/orders/new')
  }
}

export type StaffOrdersApi = ReturnType<typeof staffOrdersApi>
