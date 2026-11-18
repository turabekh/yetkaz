import { defineStore } from 'pinia'
import { ApiError } from '../api/client'
import { categoriesApi, type CategoriesApi, type Category, type CategoryCreateInput, type CategoryNames } from '../api/categories'
import type { FieldErrors } from '../api/types'
import { swapSibling } from '../domain/categoryTree'

export type CategoryListState = 'idle' | 'loading' | 'ready' | 'error'

export interface CategoryActionError {
  code: string
  fields: FieldErrors | null
}

function errorOf(error: unknown): CategoryActionError {
  return error instanceof ApiError ? { code: error.code, fields: error.fields } : { code: 'unknown', fields: null }
}

export const useCategoriesStore = defineStore('categories', {
  state: () => ({
    items: [] as Category[],
    state: 'idle' as CategoryListState,
    errorCode: null as string | null,
    pending: false,
    actionError: null as CategoryActionError | null,
    savedId: null as string | null
  }),
  actions: {
    async load(client: CategoriesApi = categoriesApi()) {
      this.state = 'loading'
      this.errorCode = null
      try {
        this.items = (await client.list()).items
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
    create(input: CategoryCreateInput, client: CategoriesApi = categoriesApi()): Promise<boolean> {
      const body = { name_uz: input.name_uz.trim(), name_ru: input.name_ru.trim(), parent_id: input.parent_id }
      return this.run(async () => (await client.create(body)).id, client)
    },
    rename(id: string, names: CategoryNames, client: CategoriesApi = categoriesApi()): Promise<boolean> {
      const body = { name_uz: names.name_uz.trim(), name_ru: names.name_ru.trim() }
      return this.run(async () => (await client.rename(id, body)).id, client)
    },
    move(id: string, parentId: string | null, client: CategoriesApi = categoriesApi()): Promise<boolean> {
      return this.run(async () => (await client.move(id, parentId)).id, client)
    },
    shift(
      parentId: string | null,
      siblingIds: readonly string[],
      index: number,
      direction: -1 | 1,
      client: CategoriesApi = categoriesApi()
    ): Promise<boolean> {
      const ids = swapSibling(siblingIds, index, direction)
      const id = siblingIds[index]
      if (!ids || !id) return Promise.resolve(false)
      return this.run(async () => {
        await client.reorder(parentId, ids)
        return id
      }, client)
    },
    remove(id: string, client: CategoriesApi = categoriesApi()): Promise<boolean> {
      return this.run(async () => {
        await client.remove(id)
        return null
      }, client)
    },
    async run(call: () => Promise<string | null>, client: CategoriesApi): Promise<boolean> {
      if (this.pending) return false
      this.pending = true
      this.actionError = null
      this.savedId = null
      try {
        const id = await call()
        this.items = (await client.list()).items
        this.savedId = id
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
