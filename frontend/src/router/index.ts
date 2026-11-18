import { defineRouter } from '#q-app'
import { createRouter, createWebHistory } from 'vue-router'
import { routes } from './routes'
import { installGuards, installSessionLoss } from './guards'
import { bindImpersonationEnded } from '../core/stores/session'

export default defineRouter(() => {
  const router = createRouter({
    scrollBehavior: () => ({ left: 0, top: 0 }),
    routes,
    history: createWebHistory(import.meta.env.VUE_ROUTER_BASE)
  })
  installGuards(router)
  installSessionLoss(router)
  bindImpersonationEnded()
  return router
})
