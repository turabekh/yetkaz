import { computed, onBeforeUnmount, ref, watch, type ComputedRef, type Ref } from 'vue'
import { useBrandStore } from '../../../core/stores/brand'
import { useI18n } from 'vue-i18n'
import { Notify } from 'quasar'
import { hasAnyRole } from '../../../core/auth/access'
import { newOrderAlertRoles, newOrdersLinkFor, newOrdersPollMs, readAlertsEnabled, writeAlertsEnabled, type AlertOrder, type PreferenceStorage } from '../../../core/domain/newOrderAlerts'
import { useNewOrdersStore } from '../../../core/stores/newOrders'
import { useSessionStore } from '../../../core/stores/session'
import { playBeep, requestNotificationPermission, showBrowserNotification, unlockAudio } from './orderAlertSignals'

function deviceStorage(): PreferenceStorage | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

function notificationTag(orderId: string): string {
  return `yetkaz-new-order-${orderId}`
}

function toast(message: string) {
  try {
    Notify.create({ message, icon: 'o_notifications_active', color: 'primary', position: 'top', timeout: 6000 })
  } catch {
    return
  }
}

export interface NewOrderAlerts {
  active: ComputedRef<boolean>
  count: ComputedRef<number>
  link: ComputedRef<string | null>
  soundOn: Ref<boolean>
  enabling: Ref<boolean>
  toggleSound: () => void
}

export function useNewOrderAlerts(): NewOrderAlerts {
  const { t } = useI18n()
  const session = useSessionStore()
  const store = useNewOrdersStore()
  const storage = deviceStorage()
  const soundOn = ref(readAlertsEnabled(storage))
  const enabling = ref(false)
  const watcherKey = computed(() => {
    const roles = session.roles ?? null
    if (session.status !== 'signed_in' || !hasAnyRole(roles, newOrderAlertRoles)) return null
    return `${session.me?.id ?? ''}|${(roles ?? []).join(',')}`
  })
  const active = computed(() => watcherKey.value !== null)
  const count = computed(() => (active.value ? store.count : 0))
  const link = computed(() => newOrdersLinkFor(session.roles ?? null))
  let timer: ReturnType<typeof setInterval> | null = null
  let run = 0
  let releaseGesture: (() => void) | null = null

  function announce(fresh: AlertOrder[]) {
    const first = fresh[0]
    if (!first) return
    const message = fresh.length === 1 ? t('staffAlerts.newOrder', { number: first.number }) : t('staffAlerts.newOrders', { number: first.number, n: fresh.length })
    toast(message)
    if (!soundOn.value) return
    playBeep()
    showBrowserNotification(t('staffAlerts.notificationTitle', { app: useBrandStore().name || t('app.name') }), message, notificationTag(first.id))
  }

  async function tick(current: number) {
    const fresh = await store.refresh()
    if (current !== run) return
    announce(fresh)
  }

  function stop() {
    run += 1
    store.cancel()
    if (timer !== null) clearInterval(timer)
    timer = null
  }

  function start() {
    stop()
    const current = run
    void tick(current)
    timer = setInterval(() => void tick(current), newOrdersPollMs)
  }

  function unlockOnGesture(on: boolean) {
    releaseGesture?.()
    releaseGesture = null
    if (!on || typeof document === 'undefined') return
    const unlock = () => {
      releaseGesture?.()
      releaseGesture = null
      void unlockAudio()
    }
    document.addEventListener('pointerdown', unlock, true)
    document.addEventListener('keydown', unlock, true)
    releaseGesture = () => {
      document.removeEventListener('pointerdown', unlock, true)
      document.removeEventListener('keydown', unlock, true)
    }
  }

  watch(watcherKey, (key) => (key === null ? stop() : start()), { immediate: true })
  watch(soundOn, unlockOnGesture, { immediate: true })
  onBeforeUnmount(() => {
    stop()
    unlockOnGesture(false)
  })

  function toggleSound() {
    if (soundOn.value) {
      soundOn.value = false
      writeAlertsEnabled(storage, false)
      return
    }
    enabling.value = true
    const audioReady = unlockAudio()
    const permission = requestNotificationPermission()
    void Promise.all([audioReady, permission]).then(() => {
      playBeep()
      soundOn.value = true
      writeAlertsEnabled(storage, true)
    }).finally(() => {
      enabling.value = false
    })
  }

  return { active, count, link, soundOn, enabling, toggleSound }
}
