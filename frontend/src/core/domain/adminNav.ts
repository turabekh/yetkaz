import type { Role } from '../api/types'

export interface AdminNavItem {
  name: string
  to: string
  labelKey: string
  icon: string
  roles: readonly Role[]
  devOnly?: boolean
}

const adminRoles: readonly Role[] = ['owner', 'admin']

export const adminNav: readonly AdminNavItem[] = [
  { name: 'admin-home', to: '/admin', labelKey: 'adminNav.home', icon: 'o_home', roles: adminRoles },
  { name: 'admin-orders', to: '/admin/orders', labelKey: 'adminNav.orders', icon: 'o_receipt_long', roles: adminRoles },
  { name: 'admin-payments', to: '/admin/payments', labelKey: 'adminNav.payments', icon: 'o_payments', roles: adminRoles },
  { name: 'admin-products', to: '/admin/products', labelKey: 'adminNav.products', icon: 'o_inventory_2', roles: adminRoles },
  { name: 'admin-product-import', to: '/admin/products/import', labelKey: 'adminNav.productImport', icon: 'o_upload_file', roles: adminRoles },
  { name: 'admin-scan', to: '/admin/scan', labelKey: 'adminNav.scan', icon: 'o_qr_code_scanner', roles: adminRoles },
  { name: 'admin-suppliers', to: '/admin/suppliers', labelKey: 'adminNav.suppliers', icon: 'o_local_shipping', roles: adminRoles },
  { name: 'admin-stock', to: '/admin/stock', labelKey: 'adminNav.stock', icon: 'o_warehouse', roles: adminRoles },
  { name: 'admin-receipts', to: '/admin/receipts', labelKey: 'adminNav.receipts', icon: 'o_move_to_inbox', roles: adminRoles },
  { name: 'admin-stock-adjust', to: '/admin/stock/adjust', labelKey: 'adminNav.stockAdjust', icon: 'o_remove_shopping_cart', roles: adminRoles },
  { name: 'admin-stocktakes', to: '/admin/stocktakes', labelKey: 'adminNav.stocktakes', icon: 'o_fact_check', roles: adminRoles },
  { name: 'admin-reports', to: '/admin/reports', labelKey: 'adminNav.reports', icon: 'o_bar_chart', roles: adminRoles },
  { name: 'admin-categories', to: '/admin/categories', labelKey: 'adminNav.categories', icon: 'o_category', roles: adminRoles },
  { name: 'admin-delivery-zones', to: '/admin/delivery-zones', labelKey: 'adminNav.deliveryZones', icon: 'o_map', roles: adminRoles },
  { name: 'admin-staff', to: '/admin/staff', labelKey: 'adminNav.staff', icon: 'o_group', roles: adminRoles },
  { name: 'admin-aliases', to: '/admin/aliases', labelKey: 'adminNav.aliases', icon: 'o_spellcheck', roles: adminRoles },
  { name: 'admin-audit', to: '/admin/audit', labelKey: 'adminNav.audit', icon: 'o_history', roles: adminRoles },
  { name: 'admin-settings', to: '/admin/settings', labelKey: 'adminNav.settings', icon: 'o_settings', roles: adminRoles },
  { name: 'admin-flags', to: '/admin/flags', labelKey: 'adminNav.flags', icon: 'o_toggle_on', roles: adminRoles },
  { name: 'admin-dev', to: '/admin/dev', labelKey: 'adminNav.dev', icon: 'o_construction', roles: adminRoles, devOnly: true },
  {
    name: 'admin-dev-components',
    to: '/admin/dev/components',
    labelKey: 'adminNav.components',
    icon: 'o_widgets',
    roles: adminRoles
  }
]

export function visibleNav(
  userRoles: readonly string[] | null,
  items: readonly AdminNavItem[] = adminNav,
  devAvailable = false
): AdminNavItem[] {
  if (!userRoles) return []
  return items.filter(
    (item) => (devAvailable || !item.devOnly) && item.roles.some((role) => userRoles.includes(role))
  )
}
