import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { currentUserAgent, isAndroidShell } from '../androidShell'
import { browserStorage, type KeyValueStorage } from '../storage'
import { isInTelegram } from '../telegram'

export interface InstallPromptEvent {
  preventDefault(): void
  prompt(): Promise<unknown>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

export interface InstallEnvironment {
  userAgent: string
  maxTouchPoints: number
  standalone: boolean
  inTelegram: boolean
}

export type InstallOffer = 'prompt' | 'ios' | 'none'

export const installDismissedKey = 'yetkaz.install.dismissed'

export function isIos(userAgent: string, maxTouchPoints: number): boolean {
  if (/iPhone|iPad|iPod/.test(userAgent)) return true
  return userAgent.includes('Macintosh') && maxTouchPoints > 1
}

export function installOffer(input: { environment: InstallEnvironment; canPrompt: boolean; installed: boolean; dismissed: boolean }): InstallOffer {
  const { environment } = input
  if (input.installed || input.dismissed) return 'none'
  if (environment.standalone || environment.inTelegram || isAndroidShell(environment.userAgent)) return 'none'
  if (input.canPrompt) return 'prompt'
  return isIos(environment.userAgent, environment.maxTouchPoints) ? 'ios' : 'none'
}

export function currentInstallEnvironment(): InstallEnvironment {
  const navigator = globalThis.navigator as (Navigator & { standalone?: boolean }) | undefined
  const displayStandalone = typeof globalThis.matchMedia === 'function' && globalThis.matchMedia('(display-mode: standalone)').matches
  return {
    userAgent: currentUserAgent(),
    maxTouchPoints: navigator?.maxTouchPoints ?? 0,
    standalone: displayStandalone || navigator?.standalone === true,
    inTelegram: isInTelegram()
  }
}

export const useInstallStore = defineStore('install', () => {
  const promptEvent = shallowRef<InstallPromptEvent | null>(null)
  const installed = ref(false)
  const dismissed = ref(false)
  const pending = ref(false)
  const canPrompt = computed(() => promptEvent.value !== null)

  function listen(target: Pick<EventTarget, 'addEventListener'>, storage: KeyValueStorage = browserStorage()) {
    dismissed.value = storage.read(installDismissedKey) === '1'
    target.addEventListener('beforeinstallprompt', (event) => {
      const offered = event as unknown as InstallPromptEvent
      offered.preventDefault()
      promptEvent.value = offered
    })
    target.addEventListener('appinstalled', () => {
      installed.value = true
      promptEvent.value = null
    })
  }

  function offer(environment: InstallEnvironment = currentInstallEnvironment()): InstallOffer {
    return installOffer({ environment, canPrompt: canPrompt.value, installed: installed.value, dismissed: dismissed.value })
  }

  async function install() {
    const event = promptEvent.value
    if (!event || pending.value) return
    pending.value = true
    try {
      await event.prompt()
      const choice = await event.userChoice
      if (choice.outcome === 'accepted') installed.value = true
    } catch {
      return
    } finally {
      promptEvent.value = null
      pending.value = false
    }
  }

  function dismiss(storage: KeyValueStorage = browserStorage()) {
    dismissed.value = true
    storage.write(installDismissedKey, '1')
  }

  return { promptEvent, installed, dismissed, pending, canPrompt, listen, offer, install, dismiss }
})
