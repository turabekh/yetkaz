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
  },
  money: { unit: 'сум' },
  units: { piece: 'шт', kg: 'кг', litre: 'л' },
  base: {
    loading: 'Загрузка',
    qty: { increase: 'Увеличить', decrease: 'Уменьшить', remove: 'Убрать', value: 'Количество' },
    mic: {
      idle: 'Нажмите и говорите',
      recording: 'Отпустите, и мы отправим',
      sending: 'Отправляем',
      error: 'Плохо расслышали. Скажите ещё раз или напишите.',
      cancelHint: 'Сдвиньте в сторону, чтобы отменить',
      label: 'Голосовой заказ'
    }
  },
  gallery: {
    title: 'Компоненты',
    buttons: 'Кнопки',
    cards: 'Карточки',
    stepper: 'Выбор количества',
    pills: 'Статусы',
    money: 'Цены',
    empty: 'Пустое состояние',
    mic: 'Микрофон',
    primary: 'Основная',
    secondary: 'Второстепенная',
    quiet: 'Простая',
    danger: 'Опасная',
    large: 'Большая',
    disabled: 'Недоступна',
    cardTitle: 'Заголовок карточки',
    cardBody: 'Текст карточки здесь.',
    pillDone: 'Есть',
    pillAttention: 'Мало',
    pillDanger: 'Нет в наличии',
    pillInfo: 'Собирается',
    pillNeutral: 'Новый',
    emptyText: 'Ваша корзина пока пуста',
    emptyAction: 'Перейти в каталог',
    lastEvent: 'Последнее событие: {event}',
    none: 'нет'
  }
}

export default ru
