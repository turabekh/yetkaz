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
  layout: { title: '{app} · {section}' },
  locale: {
    label: 'Язык',
    short: { uz: 'UZ', ru: 'RU', en: 'EN' },
    names: { uz: 'Узбекский', ru: 'Русский', en: 'Английский' }
  },
  auth: {
    title: 'Вход для сотрудников',
    username: 'Логин',
    password: 'Пароль',
    submit: 'Войти',
    signOut: 'Выйти',
    signedInAs: 'Вы вошли как {username}',
    forbiddenTitle: 'Нет доступа к этому разделу',
    forbiddenText: 'У вашей учётной записи нет роли для этого раздела. Войдите под другой.',
    goHome: 'На главную'
  },
  errors: {
    auth: {
      invalid_credentials: 'Неверный логин или пароль.',
      not_signed_in: 'Войдите, чтобы продолжить.',
      session_expired: 'Сеанс истёк. Войдите снова.',
      forbidden_role: 'У вас нет прав на это действие.',
      password_too_short: 'Пароль должен быть не короче 12 символов.',
      too_many_attempts: 'Слишком много попыток. Попробуйте снова через 15 минут.',
      store_not_configured: 'Магазин ещё не настроен. Обратитесь к администратору.'
    },
    unknown: 'Что-то пошло не так. Попробуйте ещё раз.',
    network: 'Нет связи с интернетом. Проверьте подключение и попробуйте снова.',
    internal: 'Ошибка на сервере. Попробуйте чуть позже.',
    not_found: 'Не найдено.',
    conflict: 'Данные изменились. Обновите страницу и попробуйте снова.',
    forbidden: 'У вас нет прав на это действие.',
    unauthorized: 'Войдите, чтобы продолжить.',
    validation: { failed: 'Проверьте поля.' },
    domain: { error: 'Не удалось выполнить действие.' },
    field: {
      invalid: 'Неверное значение',
      missing: 'Обязательное поле',
      string_too_short: 'Слишком коротко',
      string_too_long: 'Слишком длинно',
      int_parsing: 'Введите целое число',
      float_parsing: 'Введите число'
    }
  },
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
