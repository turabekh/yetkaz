import { api, type ApiClient } from './client'
import type { ProductUnit } from './products'

export interface BarcodeProduct {
  id: string
  name_uz: string
  name_ru: string
  unit: ProductUnit
  step: string
  is_weighed: boolean
  price: number
  active: boolean
  barcodes: string[]
}

export interface BarcodeLookup {
  product: BarcodeProduct
}

export function barcodePath(code: string): string {
  return encodeURIComponent(code)
}

export function barcodesApi(client: ApiClient = api) {
  return {
    lookup: (code: string) => client.request<BarcodeLookup>(`/staff/barcodes/${barcodePath(code)}`)
  }
}

export type BarcodesApi = ReturnType<typeof barcodesApi>
