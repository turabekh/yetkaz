import type { Messages } from './index'

const ru: Messages = {
  app: { name: 'Yetkaz' },
  customer: { title: 'Магазин', placeholder: 'Скоро здесь будет каталог.' },
  staff: { title: 'Сотрудники', placeholder: 'Здесь будут сборка, доставка и касса.' },
  admin: { title: 'Управление', placeholder: 'Здесь будут склад, заказы и настройки.' },
  health: {
    label: 'Сервер',
    idle: 'Не проверен',
    loading: 'Проверяем',
    ok: 'Работает',
    down: 'Не работает',
    retry: 'Проверить снова',
    summary: '{label}: {state}',
    summaryWithVersion: '{label}: {state} · v{version}'
  }
}

export default ru
