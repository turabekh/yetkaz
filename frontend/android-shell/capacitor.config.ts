export const userAgentMarker = 'YetkazAndroid'

export const paymentHosts = ['my.click.uz', '*.click.uz', 'checkout.paycom.uz', 'test.paycom.uz']

export type AndroidShellConfig = {
  appId: string
  appName: string
  webDir: string
  appendUserAgent: string
  server: { url: string; cleartext: boolean; allowNavigation: string[] }
  android: { allowMixedContent: boolean; webContentsDebuggingEnabled: boolean }
}

export function androidShellConfig(appUrl: string | undefined): AndroidShellConfig {
  if (!appUrl || !appUrl.startsWith('https://')) {
    throw new Error('Set YETKAZ_APP_URL to the https address of the customer app, for example https://shop.example.uz/')
  }
  return {
    appId: 'uz.yetkaz.app',
    appName: 'Yetkaz',
    webDir: '../dist/pwa',
    appendUserAgent: userAgentMarker,
    server: { url: appUrl, cleartext: false, allowNavigation: [...paymentHosts] },
    android: { allowMixedContent: false, webContentsDebuggingEnabled: false }
  }
}

export default androidShellConfig(process.env.YETKAZ_APP_URL)
