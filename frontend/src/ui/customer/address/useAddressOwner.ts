import { computed, watch } from 'vue'
import { isCustomer } from '../../../core/auth/access'
import { useAddressesStore } from '../../../core/stores/addresses'
import { useSessionStore } from '../../../core/stores/session'

export function useAddressOwner() {
  const session = useSessionStore()
  const addresses = useAddressesStore()
  const owner = computed(() => (session.status === 'signed_in' && isCustomer(session.roles) ? session.me?.id ?? null : null))
  watch([owner, () => addresses.owner], ([value]) => void addresses.syncOwner(value), { immediate: true })
  return { addresses, owner }
}
