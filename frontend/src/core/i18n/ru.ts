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
    audit: {
      invalid_cursor: 'Список изменился. Загрузите его заново.',
      invalid_date_range: 'Дата начала позже даты окончания.'
    },
    domain: { error: 'Не удалось выполнить действие.' },
    field: {
      invalid: 'Неверное значение',
      missing: 'Обязательное поле',
      string_too_short: 'Слишком коротко',
      string_too_long: 'Слишком длинно',
      int_parsing: 'Введите целое число',
      float_parsing: 'Введите число',
      invalid_type: 'Неверный тип значения для этой настройки',
      invalid_json: 'Это не корректный JSON',
      out_of_range: 'Вне допустимого диапазона',
      not_an_option: 'Выберите один из вариантов',
      secret_read_only: 'Секреты задаются только на сервере',
      env_only: 'Значение берётся из окружения сервера',
      unknown_key: 'Этой настройки больше нет'
    },
    settings: {
      invalid_type: 'Неверный тип значения для этой настройки.',
      out_of_range: 'Значение вне допустимого диапазона.',
      not_an_option: 'Выберите один из вариантов.',
      secret_read_only: 'Секреты можно изменить только на сервере.',
      env_only: 'Значение берётся из окружения сервера, здесь его изменить нельзя.',
      unknown_key: 'Этой настройки больше нет. Обновите страницу.'
    }
  },
  adminNav: { label: 'Меню администратора', home: 'Главная', audit: 'Журнал аудита', settings: 'Настройки', components: 'Компоненты (dev)' },
  settings: {
    title: 'Настройки',
    search: 'Поиск настроек',
    searchPlaceholder: 'Ключ, название или описание',
    empty: 'Нет настроек по запросу.',
    retry: 'Повторить',
    save: 'Сохранить',
    reset: 'Сбросить',
    saved: 'Сохранено',
    default: 'По умолчанию: {value}',
    range: 'Допустимо от {min} до {max}',
    changedBy: 'Изменил {who} · {when}',
    system: 'система',
    notChanged: 'Не менялось',
    on: 'Вкл',
    off: 'Выкл',
    isSet: 'Задан',
    notSet: 'Не задан',
    envVar: 'Переменная окружения {name}',
    group: {
      store: 'Магазин',
      orders: 'Заказы',
      delivery: 'Доставка',
      picking: 'Сборка',
      inventory: 'Склад',
      voice: 'Голос',
      telegram: 'Telegram',
      payments: 'Оплата',
      auth: 'Вход',
      system: 'Система'
    }
  },
  audit: {
    title: 'Журнал аудита',
    filters: 'Фильтры',
    actor: 'Кто',
    action: 'Действие',
    entity: 'Объект',
    dateFrom: 'С',
    dateTo: 'По',
    any: 'Все',
    apply: 'Применить',
    reset: 'Сбросить',
    time: 'Время',
    impersonator: 'Под чьим именем',
    summaryColumn: 'Кратко',
    system: 'Система',
    none: '—',
    empty: 'По этим фильтрам записей нет.',
    retry: 'Повторить',
    loadMore: 'Загрузить ещё',
    diffTitle: 'До и после',
    field: 'Поле',
    before: 'До',
    after: 'После',
    noChanges: 'В этой записи нет данных до и после.',
    close: 'Закрыть',
    facetsError: 'Не удалось загрузить варианты фильтров.',
    kind: { added: 'Добавлено', removed: 'Удалено', changed: 'Изменено', unchanged: 'Без изменений' },
    summary: {
      login: '{username} вошёл в систему',
      logout: 'Вышел из системы',
      loginFailed: {
        unknown_user: 'Неудачный вход: пользователя {username} нет',
        wrong_password: 'Неудачный вход {username}: неверный пароль',
        inactive: 'Неудачный вход {username}: учётная запись отключена',
        other: 'Неудачный вход {username}'
      },
      subject: '{name}',
      entityId: 'ID {id}'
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
