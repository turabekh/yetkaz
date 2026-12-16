import { register } from 'register-service-worker'
import { markUpdateReady, watchForTakeover, watchForUpdates } from '../src/core/pwa/appUpdate'

if ('serviceWorker' in navigator) watchForTakeover(navigator.serviceWorker, document, window.location, Date)

register(import.meta.env.QUASAR_SERVICE_WORKER_FILE, {
  registered: (registration) => {
    watchForUpdates(registration, document, window)
  },
  updated: () => markUpdateReady()
})

window.addEventListener('vite:preloadError', () => window.location.reload())
