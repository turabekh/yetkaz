import type { RouteRecordRaw } from 'vue-router'
import { courierRoles, operationsRoles, pickRoles, sellRoles } from '../core/auth/access'

export const routes: RouteRecordRaw[] = [
  {
    path: '/',
    component: () => import('../ui/customer/CustomerLayout.vue'),
    children: [
      { path: '', name: 'customer-home', component: () => import('../ui/customer/HomePage.vue') },
      { path: 'c/:id', name: 'customer-category', component: () => import('../ui/customer/catalog/CategoryPage.vue') },
      { path: 'p/:id', name: 'customer-product', component: () => import('../ui/customer/catalog/ProductPage.vue') },
      { path: 'search', name: 'customer-search', component: () => import('../ui/customer/catalog/SearchPage.vue') },
      { path: 'cart', name: 'customer-cart', component: () => import('../ui/customer/cart/CartPage.vue') },
      { path: 'share', name: 'customer-share', component: () => import('../ui/customer/share/SharePage.vue') },
      { path: 'account/sign-in', name: 'customer-sign-in', component: () => import('../ui/customer/account/SignInPage.vue') },
      { path: 'account/register', name: 'customer-register', component: () => import('../ui/customer/account/RegisterPage.vue') },
      { path: 'account/addresses', name: 'customer-addresses', meta: { area: 'account' }, component: () => import('../ui/customer/address/AddressesPage.vue') },
      { path: 'account/addresses/new', name: 'customer-address-new', meta: { area: 'account' }, component: () => import('../ui/customer/address/AddressFormPage.vue') },
      { path: 'account/addresses/:id', name: 'customer-address-edit', meta: { area: 'account' }, component: () => import('../ui/customer/address/AddressFormPage.vue') },
      { path: 'checkout', name: 'customer-checkout', meta: { area: 'account' }, component: () => import('../ui/customer/orders/CheckoutPage.vue') },
      { path: 'orders', name: 'customer-orders', meta: { area: 'account' }, component: () => import('../ui/customer/orders/OrdersPage.vue') },
      { path: 'orders/:id', name: 'customer-order', meta: { area: 'account' }, component: () => import('../ui/customer/orders/OrderPage.vue') },
      { path: 'account', name: 'customer-account', meta: { area: 'account' }, component: () => import('../ui/customer/account/AccountPage.vue') }
    ]
  },
  { path: '/login', name: 'login', component: () => import('../ui/staff/LoginPage.vue') },
  { path: '/d/:token', name: 'delivery-link', meta: { area: 'public' }, component: () => import('../ui/public/DeliveryLinkPage.vue') },
  { path: '/forbidden', name: 'forbidden', component: () => import('../ui/staff/ForbiddenPage.vue') },
  {
    path: '/staff',
    component: () => import('../ui/staff/StaffLayout.vue'),
    meta: { area: 'staff' },
    children: [
      { path: '', name: 'staff-home', component: () => import('../ui/staff/StaffHomePage.vue') },
      { path: 'quick-sell', name: 'staff-quick-sell', meta: { roles: sellRoles }, component: () => import('../ui/staff/sales/QuickSellPage.vue') },
      { path: 'pos', name: 'staff-pos', meta: { roles: sellRoles }, component: () => import('../ui/staff/pos/PosPage.vue') },
      { path: 'pos/shift', name: 'staff-pos-shift', meta: { roles: sellRoles }, component: () => import('../ui/staff/pos/PosShiftPage.vue') },
      { path: 'pos/receipt/:kind(sale|return)/:id', name: 'staff-pos-receipt', meta: { roles: sellRoles }, component: () => import('../ui/staff/pos/PosReceiptPage.vue') },
      { path: 'pos/return', name: 'staff-pos-return', meta: { roles: sellRoles }, component: () => import('../ui/staff/pos/PosReturnPage.vue') },
      { path: 'pos/shifts', name: 'staff-pos-shifts', meta: { roles: sellRoles }, component: () => import('../ui/staff/pos/PosShiftsPage.vue') },
      { path: 'pos/shifts/:id', name: 'staff-pos-shift-report', meta: { roles: sellRoles }, component: () => import('../ui/staff/pos/PosShiftReportPage.vue') },
      { path: 'profile', name: 'staff-profile', component: () => import('../ui/staff/StaffProfilePage.vue') },
      { path: 'sales', name: 'staff-sales', meta: { roles: sellRoles }, component: () => import('../ui/staff/sales/SalesPage.vue') },
      { path: 'picking', name: 'staff-picking', meta: { roles: pickRoles }, component: () => import('../ui/staff/picking/PickQueuePage.vue') },
      { path: 'picking/:id/slip', name: 'staff-pick-slip', meta: { roles: pickRoles }, component: () => import('../ui/staff/picking/SlipPage.vue') },
      { path: 'picking/:id', name: 'staff-pick-list', meta: { roles: pickRoles }, component: () => import('../ui/staff/picking/PickListPage.vue') },
      { path: 'courier', name: 'staff-courier', meta: { roles: courierRoles }, component: () => import('../ui/staff/courier/CourierPage.vue') },
      { path: 'operations', name: 'staff-operations', meta: { roles: operationsRoles }, component: () => import('../ui/staff/operations/OperationsPage.vue') },
      { path: 'voice', name: 'staff-voice', meta: { roles: operationsRoles }, component: () => import('../ui/staff/voice/VoicePage.vue') }
    ]
  },
  {
    path: '/admin',
    component: () => import('../ui/admin/AdminLayout.vue'),
    meta: { area: 'admin' },
    children: [
      { path: '', name: 'admin-home', component: () => import('../ui/admin/AdminHomePage.vue') },
      { path: 'dashboard/:metric', name: 'admin-dashboard-items', component: () => import('../ui/admin/dashboard/DashboardItemsPage.vue') },
      { path: 'orders', name: 'admin-orders', component: () => import('../ui/admin/orders/OrdersPage.vue') },
      { path: 'orders/:id', name: 'admin-order', component: () => import('../ui/admin/orders/OrderPage.vue') },
      { path: 'aliases', name: 'admin-aliases', component: () => import('../ui/admin/aliases/AliasesPage.vue') },
      { path: 'audit', name: 'admin-audit', component: () => import('../ui/admin/AuditPage.vue') },
      { path: 'settings', name: 'admin-settings', component: () => import('../ui/admin/SettingsPage.vue') },
      { path: 'products', name: 'admin-products', component: () => import('../ui/admin/ProductsPage.vue') },
      { path: 'products/import', name: 'admin-product-import', component: () => import('../ui/admin/ProductImportPage.vue') },
      { path: 'products/new', name: 'admin-product-new', component: () => import('../ui/admin/ProductFormPage.vue') },
      { path: 'products/:id', name: 'admin-product-edit', component: () => import('../ui/admin/ProductFormPage.vue') },
      { path: 'scan', name: 'admin-scan', component: () => import('../ui/admin/ScanPage.vue') },
      { path: 'suppliers', name: 'admin-suppliers', component: () => import('../ui/admin/receiving/SuppliersPage.vue') },
      { path: 'receipts', name: 'admin-receipts', component: () => import('../ui/admin/receiving/ReceiptsPage.vue') },
      { path: 'receipts/:id', name: 'admin-receipt', component: () => import('../ui/admin/receiving/ReceiptPage.vue') },
      { path: 'stock', name: 'admin-stock', component: () => import('../ui/admin/stock/StockPage.vue') },
      { path: 'stock/:productId/history', name: 'admin-stock-history', component: () => import('../ui/admin/stock/ProductHistoryPage.vue') },
      { path: 'stock/adjust', name: 'admin-stock-adjust', component: () => import('../ui/admin/stock/StockAdjustPage.vue') },
      { path: 'stocktakes', name: 'admin-stocktakes', component: () => import('../ui/admin/stocktake/StocktakesPage.vue') },
      { path: 'stocktakes/:id', name: 'admin-stocktake', component: () => import('../ui/admin/stocktake/StocktakePage.vue') },
      { path: 'reports', name: 'admin-reports', component: () => import('../ui/admin/reports/ReportsPage.vue') },
      { path: 'categories', name: 'admin-categories', component: () => import('../ui/admin/CategoriesPage.vue') },
      { path: 'payments', name: 'admin-payments', component: () => import('../ui/admin/payments/PaymentsPage.vue') },
      { path: 'delivery-zones', name: 'admin-delivery-zones', component: () => import('../ui/admin/delivery/DeliveryZonesPage.vue') },
      { path: 'branding', name: 'admin-branding', component: () => import('../ui/admin/branding/BrandingPage.vue') },
      { path: 'staff', name: 'admin-staff', component: () => import('../ui/admin/StaffPage.vue') },
      { path: 'share', name: 'admin-share', component: () => import('../ui/admin/share/SharePage.vue') },
      { path: 'connections', name: 'admin-connections', component: () => import('../ui/admin/connections/ConnectionsPage.vue') },
      { path: 'flags', name: 'admin-flags', component: () => import('../ui/admin/FlagsPage.vue') },
      { path: 'dev', name: 'admin-dev', component: () => import('../ui/admin/dev/DevPage.vue') },
      { path: 'dev/components', name: 'admin-dev-components', component: () => import('../ui/admin/dev/ComponentGalleryPage.vue') }
    ]
  },
  {
    path: '/platform',
    component: () => import('../ui/platform/PlatformLayout.vue'),
    children: [
      { path: '', name: 'platform-shops', meta: { platform: 'member' }, component: () => import('../ui/platform/ShopsPage.vue') },
      { path: 'login', name: 'platform-login', meta: { platform: 'guest' }, component: () => import('../ui/platform/PlatformLoginPage.vue') },
      { path: 'not-here', name: 'platform-not-here', meta: { platform: 'notHere' }, component: () => import('../ui/platform/PlatformNotHerePage.vue') },
      { path: 'shops/new', name: 'platform-shop-new', meta: { platform: 'member' }, component: () => import('../ui/platform/ShopNewPage.vue') },
      { path: 'shops/:id', name: 'platform-shop', meta: { platform: 'member' }, component: () => import('../ui/platform/ShopPage.vue') }
    ]
  },
  { path: '/:catchAll(.*)*', redirect: '/' }
]
