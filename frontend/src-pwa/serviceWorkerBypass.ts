export const serviceWorkerBypass: readonly RegExp[] = [/^\/api(\/|$)/, /^\/telegram(\/|$)/, /^\/manifest\.json$/]

export function bypassServerRoutes(options: { navigateFallbackDenylist?: RegExp[] | undefined; exclude?: (string | RegExp)[] | undefined }): void {
  options.exclude = [...(options.exclude ?? []), /manifest\.json$/]
  options.navigateFallbackDenylist = [...(options.navigateFallbackDenylist ?? []), ...serviceWorkerBypass]
}
