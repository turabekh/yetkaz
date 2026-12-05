import type { Router } from 'vue-router'
import { api, type ApiClient } from '../core/api/client'
import { decideAccess, forbiddenPath, hasAnyRole, signInPathFor, type Area } from '../core/auth/access'
import type { Role } from '../core/api/types'
import { useSessionStore } from '../core/stores/session'
import { androidShellAllowsRoute, androidShellHome, currentUserAgent, isAndroidShell } from '../core/androidShell'

declare module 'vue-router' {
  interface RouteMeta {
    area?: Area
    roles?: readonly Role[]
  }
}

export function installGuards(router: Router, userAgent: () => string = currentUserAgent) {
  router.beforeEach(async (to) => {
    if (isAndroidShell(userAgent()) && !androidShellAllowsRoute(to.name)) return { path: androidShellHome }
    const area = to.meta.area ?? 'public'
    if (area === 'public') return true
    const session = useSessionStore()
    await session.ensureLoaded()
    const decision = decideAccess(area, to.fullPath, session.roles)
    if (decision.kind === 'login') return { path: signInPathFor(area), query: { next: decision.next } }
    if (decision.kind === 'forbidden') return { path: forbiddenPath, query: { from: to.fullPath } }
    if (!hasAnyRole(session.roles, to.meta.roles)) return { path: forbiddenPath, query: { from: to.fullPath } }
    return true
  })
}

export function installSessionLoss(router: Router, client: ApiClient = api) {
  client.setOnSessionLost(() => {
    const wasSignedIn = useSessionStore().sessionLost()
    const current = router.currentRoute.value
    if (!wasSignedIn || (current.meta.area ?? 'public') === 'public') return
    void router.replace({ path: signInPathFor(current.meta.area ?? 'public'), query: { next: current.fullPath } })
  })
}
