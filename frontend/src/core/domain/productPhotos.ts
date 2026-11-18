import type { ProductPhoto } from '../api/products'

export const maxProductPhotos = 8

export function photoOrderWithFirst(photos: ProductPhoto[], photoId: string): string[] {
  const ids = photos.map((photo) => photo.id)
  if (!ids.includes(photoId)) return ids
  return [photoId, ...ids.filter((id) => id !== photoId)]
}
