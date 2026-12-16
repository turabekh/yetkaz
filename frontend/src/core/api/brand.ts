import { api, type ApiClient } from './client'

export interface BrandColors {
  primary: string
  primary_press: string
  primary_tint: string
  primary_dark: string
  primary_dark_press: string
  primary_dark_tint: string
}

export interface BrandLogo {
  s64: string
  s192: string
  s512: string
}

export interface Brand {
  name: string
  short_name: string
  tagline_uz: string
  tagline_ru: string
  colors: BrandColors
  logo: BrandLogo | null
  version: string | number
}

export interface AdminBrand extends Brand {
  logo_uploaded: boolean
}

export interface BrandInput {
  name: string
  short_name: string
  tagline_uz: string
  tagline_ru: string
  primary_color: string
}

export function createBrandApi(client: Pick<ApiClient, 'request'> = api) {
  return {
    publicBrand: () => client.request<Brand>('/public/brand'),
    adminBrand: () => client.request<AdminBrand>('/admin/brand'),
    save: (input: BrandInput) =>
      client.request<AdminBrand>('/admin/brand', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) }),
    uploadLogo: (file: Blob) => {
      const form = new FormData()
      form.append('file', file)
      return client.request<AdminBrand>('/admin/brand/logo', { method: 'POST', body: form })
    },
    removeLogo: () => client.request<AdminBrand>('/admin/brand/logo', { method: 'DELETE' })
  }
}

export type BrandApi = ReturnType<typeof createBrandApi>
export const brandApi = createBrandApi()
