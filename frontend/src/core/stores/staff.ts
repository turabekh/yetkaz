import { defineStore } from 'pinia'
import { api, ApiError, type ApiClient } from '../api/client'
import type { FieldErrors, Role, StaffCreateInput, StaffMember } from '../api/types'
import { orderRoles } from '../domain/staff'

export type StaffListState = 'idle' | 'loading' | 'ready' | 'error'

export interface StaffActionError {
  code: string
  fields: FieldErrors | null
}

function errorOf(error: unknown): StaffActionError {
  return error instanceof ApiError ? { code: error.code, fields: error.fields } : { code: 'unknown', fields: null }
}

function byUsername(a: StaffMember, b: StaffMember): number {
  return a.username.localeCompare(b.username)
}

export const useStaffStore = defineStore('staff', {
  state: () => ({
    items: [] as StaffMember[],
    state: 'idle' as StaffListState,
    errorCode: null as string | null,
    pending: false,
    actionError: null as StaffActionError | null,
    savedId: null as string | null
  }),
  actions: {
    async load(client: ApiClient = api) {
      this.state = 'loading'
      this.errorCode = null
      try {
        const list = await client.listStaff()
        this.items = list.items
        this.state = 'ready'
      } catch (error) {
        this.items = []
        this.errorCode = errorOf(error).code
        this.state = 'error'
      }
    },
    clearActionError() {
      this.actionError = null
    },
    async create(input: StaffCreateInput, client: ApiClient = api): Promise<boolean> {
      const body = { ...input, username: input.username.trim(), roles: orderRoles(input.roles) }
      return this.run(() => client.createStaff(body))
    },
    async setRoles(id: string, selected: Role[], client: ApiClient = api): Promise<boolean> {
      return this.run(() => client.setStaffRoles(id, orderRoles(selected)))
    },
    async resetPassword(id: string, password: string, client: ApiClient = api): Promise<boolean> {
      return this.run(() => client.resetStaffPassword(id, password))
    },
    async setActive(id: string, active: boolean, client: ApiClient = api): Promise<boolean> {
      return this.run(() => client.setStaffActive(id, active))
    },
    async run(call: () => Promise<StaffMember>): Promise<boolean> {
      if (this.pending) return false
      this.pending = true
      this.actionError = null
      this.savedId = null
      try {
        const member = await call()
        const others = this.items.filter((item) => item.id !== member.id)
        this.items = [...others, member].sort(byUsername)
        this.savedId = member.id
        return true
      } catch (error) {
        this.actionError = errorOf(error)
        return false
      } finally {
        this.pending = false
      }
    }
  }
})
