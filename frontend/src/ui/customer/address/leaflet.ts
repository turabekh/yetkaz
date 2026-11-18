import type * as Leaflet from 'leaflet'

export type LeafletModule = typeof Leaflet

export async function loadLeaflet(): Promise<LeafletModule> {
  const [module] = await Promise.all([import('leaflet'), import('leaflet/dist/leaflet.css')])
  return (module as { default?: LeafletModule }).default ?? module
}
