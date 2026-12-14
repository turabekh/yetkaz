import { register } from 'register-service-worker'
import { markUpdateReady, watchForUpdates } from '../src/core/pwa/appUpdate'

register(import.meta.env.QUASAR_SERVICE_WORKER_FILE, {
  registered: (registration) => {
    watchForUpdates(registration, document, window)
  },
  updated: () => markUpdateReady()
})

window.addEventListener('vite:preloadError', () => window.location.reload())
