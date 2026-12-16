import { defineConfig } from '#q-app'
import { bypassServerRoutes } from './src-pwa/serviceWorkerBypass'

export default defineConfig(() => ({
  boot: ['app'],
  css: ['app.scss'],
  extras: ['material-icons-outlined'],
  build: {
    target: { browser: ['es2022', 'firefox115', 'chrome115', 'safari14'] },
    typescript: { strict: true, vueShim: true },
    vueRouterMode: 'history'
  },
  devServer: {
    host: '0.0.0.0',
    port: 9042,
    open: false,
    allowedHosts: ['localhost', 'web', '.trycloudflare.com'],
    proxy: {
      '/manifest.json': {
        target: process.env.API_PROXY_TARGET ?? 'http://localhost:8042',
        rewrite: () => '/api/public/manifest.webmanifest'
      },
      '/api': {
        target: process.env.API_PROXY_TARGET ?? 'http://localhost:8042',
        changeOrigin: true
      }
    }
  },
  framework: {
    iconSet: 'material-icons-outlined',
    lang: 'uz-Latn',
    plugins: ['Notify']
  },
  pwa: {
    workboxMode: 'GenerateSW',
    extendPWAGenerateSWOptions: bypassServerRoutes
  }
}))
