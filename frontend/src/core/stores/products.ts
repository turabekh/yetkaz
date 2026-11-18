import { defineStore } from 'pinia'
import { ApiError } from '../api/client'
import {
  productsApi,
  type Product,
  type ProductDetail,
  type ProductQuery,
  type ProductStatus,
  type ProductsApi
} from '../api/products'
import type { FieldErrors } from '../api/types'
import { productInput, productPatch, type ProductForm } from '../domain/productForm'
import { photoOrderWithFirst } from '../domain/productPhotos'

export type ProductListState = 'idle' | 'loading' | 'ready' | 'error'
export type ProductEditorState = 'idle' | 'loading' | 'ready' | 'error'

export interface ProductActionError {
  code: string
  fields: FieldErrors | null
}

export const productPageSize = 50

function errorOf(error: unknown): ProductActionError {
  return error instanceof ApiError ? { code: error.code, fields: error.fields } : { code: 'unknown', fields: null }
}

export const useProductsStore = defineStore('products', {
  state: () => ({
    items: [] as Product[],
    total: 0,
    query: { q: '', categoryId: null, status: 'all', limit: productPageSize, offset: 0 } as ProductQuery,
    state: 'idle' as ProductListState,
    errorCode: null as string | null,
    requestSeq: 0,
    current: null as ProductDetail | null,
    editorState: 'idle' as ProductEditorState,
    editorErrorCode: null as string | null,
    pending: false,
    actionError: null as ProductActionError | null,
    saved: false,
    photoPending: false,
    photoErrorCode: null as string | null
  }),
  actions: {
    async load(client: ProductsApi = productsApi()) {
      const seq = this.requestSeq + 1
      this.requestSeq = seq
      this.state = 'loading'
      this.errorCode = null
      try {
        const page = await client.list({ ...this.query })
        if (seq !== this.requestSeq) return
        this.items = page.items
        this.total = page.total
        this.state = 'ready'
      } catch (error) {
        if (seq !== this.requestSeq) return
        this.items = []
        this.total = 0
        this.errorCode = errorOf(error).code
        this.state = 'error'
      }
    },
    search(q: string, client?: ProductsApi) {
      this.query = { ...this.query, q, offset: 0 }
      return this.load(client)
    },
    filterCategory(categoryId: string | null, client?: ProductsApi) {
      this.query = { ...this.query, categoryId, offset: 0 }
      return this.load(client)
    },
    filterStatus(status: ProductStatus, client?: ProductsApi) {
      this.query = { ...this.query, status, offset: 0 }
      return this.load(client)
    },
    goToPage(page: number, client?: ProductsApi) {
      this.query = { ...this.query, offset: Math.max(0, page) * this.query.limit }
      return this.load(client)
    },
    async open(id: string | null, client: ProductsApi = productsApi()) {
      this.actionError = null
      this.photoErrorCode = null
      this.saved = false
      this.editorErrorCode = null
      if (id === null) {
        this.current = null
        this.editorState = 'ready'
        return
      }
      this.editorState = 'loading'
      try {
        this.current = await client.get(id)
        this.editorState = 'ready'
      } catch (error) {
        this.current = null
        this.editorErrorCode = errorOf(error).code
        this.editorState = 'error'
      }
    },
    async save(initial: ProductForm, form: ProductForm, client: ProductsApi = productsApi()): Promise<ProductDetail | null> {
      if (this.pending) return null
      this.actionError = null
      this.saved = false
      const input = productInput(form)
      if (!input) {
        this.actionError = { code: 'product.price_invalid', fields: null }
        return null
      }
      this.pending = true
      try {
        const id = this.current?.id
        let result: ProductDetail
        if (id) {
          const patch = productPatch(initial, form) ?? {}
          result = Object.keys(patch).length === 0 ? this.current as ProductDetail : await client.update(id, patch)
        } else {
          result = await client.create(input)
        }
        this.current = result
        this.saved = true
        return result
      } catch (error) {
        this.actionError = errorOf(error)
        return null
      } finally {
        this.pending = false
      }
    },
    async runPhotoAction(action: (id: string) => Promise<ProductDetail>) {
      const id = this.current?.id
      if (!id || this.photoPending) return false
      this.photoPending = true
      this.photoErrorCode = null
      try {
        const result = await action(id)
        if (this.current?.id === id) this.current = { ...this.current, photo: result.photo, photos: result.photos }
        this.items = this.items.map((item) => (item.id === id ? { ...item, photo: result.photo } : item))
        return true
      } catch (error) {
        this.photoErrorCode = errorOf(error).code
        return false
      } finally {
        this.photoPending = false
      }
    },
    uploadPhoto(file: Blob, client: ProductsApi = productsApi()) {
      return this.runPhotoAction((id) => client.uploadPhoto(id, file))
    },
    removePhoto(photoId: string, client: ProductsApi = productsApi()) {
      return this.runPhotoAction((id) => client.deletePhoto(id, photoId))
    },
    makePhotoFirst(photoId: string, client: ProductsApi = productsApi()) {
      const photos = this.current?.photos ?? []
      if (photos[0]?.id === photoId) return Promise.resolve(true)
      return this.runPhotoAction((id) => client.reorderPhotos(id, photoOrderWithFirst(photos, photoId)))
    }
  }
})
