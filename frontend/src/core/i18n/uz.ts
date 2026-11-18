export default {
  app: { name: 'Yetkaz' },
  customer: { title: 'Doʻkon', placeholder: 'Tez orada shu yerda katalog boʻladi.' },
  staff: { title: 'Xodimlar', placeholder: 'Terish, yetkazish va kassa shu yerda boʻladi.' },
  admin: { title: 'Boshqaruv', placeholder: 'Ombor, buyurtmalar va sozlamalar shu yerda boʻladi.' },
  health: {
    label: 'Server',
    idle: 'Tekshirilmagan',
    loading: 'Tekshirilmoqda',
    ok: 'Ishlayapti',
    down: 'Ishlamayapti',
    retry: 'Qayta tekshirish',
    summary: '{label}: {state}',
    summaryWithVersion: '{label}: {state} · v{version}'
  },
  money: { unit: 'soʻm' },
  units: { piece: 'dona', kg: 'kg', litre: 'l' },
  layout: { title: '{app} · {section}' },
  locale: {
    label: 'Til',
    short: { uz: 'UZ', ru: 'RU', en: 'EN' },
    names: { uz: 'Oʻzbekcha', ru: 'Ruscha', en: 'Inglizcha' }
  },
  auth: {
    title: 'Xodimlar uchun kirish',
    username: 'Login',
    password: 'Parol',
    submit: 'Kirish',
    signOut: 'Chiqish',
    signedInAs: 'Siz {username} sifatida kirdingiz',
    forbiddenTitle: 'Bu boʻlimga ruxsat yoʻq',
    forbiddenText: 'Hisobingizda bu boʻlim uchun rol yoʻq. Boshqa hisob bilan kiring.',
    goHome: 'Bosh sahifaga'
  },
  errors: {
    auth: {
      invalid_credentials: 'Login yoki parol notoʻgʻri.',
      not_signed_in: 'Davom etish uchun tizimga kiring.',
      session_expired: 'Seans tugadi. Qaytadan kiring.',
      forbidden_role: 'Bu amal uchun ruxsatingiz yoʻq.',
      password_too_short: 'Parol kamida 12 belgidan iborat boʻlishi kerak.',
      too_many_attempts: 'Juda koʻp urinish. 15 daqiqadan keyin qaytadan urinib koʻring.',
      store_not_configured: 'Doʻkon hali sozlanmagan. Administratorga murojaat qiling.'
    },
    unknown: 'Nimadir xato ketdi. Qaytadan urinib koʻring.',
    network: 'Internet aloqasi yoʻq. Aloqani tekshirib, qaytadan urinib koʻring.',
    internal: 'Serverda xatolik. Birozdan keyin qaytadan urinib koʻring.',
    not_found: 'Topilmadi.',
    conflict: 'Maʼlumot oʻzgargan. Sahifani yangilab, qaytadan urinib koʻring.',
    forbidden: 'Bu amal uchun ruxsatingiz yoʻq.',
    unauthorized: 'Davom etish uchun tizimga kiring.',
    validation: { failed: 'Maydonlarni tekshiring.' },
    audit: {
      invalid_cursor: 'Roʻyxat oʻzgardi. Qaytadan yuklang.',
      invalid_date_range: 'Boshlanish sanasi tugash sanasidan keyin.'
    },
    domain: { error: 'Bu amalni bajarib boʻlmadi.' },
    field: {
      invalid: 'Notoʻgʻri qiymat',
      missing: 'Toʻldirish shart',
      string_too_short: 'Juda qisqa',
      string_too_long: 'Juda uzun',
      int_parsing: 'Butun son kiriting',
      float_parsing: 'Son kiriting'
    }
  },
  adminNav: { label: 'Admin menyusi', home: 'Bosh sahifa', audit: 'Audit jurnali', components: 'Komponentlar (dev)' },
  audit: {
    title: 'Audit jurnali',
    filters: 'Filtrlar',
    actor: 'Bajaruvchi',
    action: 'Amal',
    entity: 'Obyekt',
    dateFrom: 'Dan',
    dateTo: 'Gacha',
    any: 'Hammasi',
    apply: 'Qoʻllash',
    reset: 'Tozalash',
    time: 'Vaqt',
    impersonator: 'Nomidan kirgan',
    summaryColumn: 'Qisqacha',
    system: 'Tizim',
    none: '—',
    empty: 'Bu filtrlar boʻyicha yozuv yoʻq.',
    retry: 'Qayta urinish',
    loadMore: 'Yana yuklash',
    diffTitle: 'Oldin va keyin',
    field: 'Maydon',
    before: 'Oldin',
    after: 'Keyin',
    noChanges: 'Bu yozuvda oldingi va keyingi maʼlumot yoʻq.',
    close: 'Yopish',
    facetsError: 'Filtr variantlarini yuklab boʻlmadi.',
    kind: { added: 'Qoʻshildi', removed: 'Oʻchirildi', changed: 'Oʻzgardi', unchanged: 'Oʻzgarmadi' },
    summary: {
      login: '{username} tizimga kirdi',
      logout: 'Tizimdan chiqdi',
      loginFailed: {
        unknown_user: 'Kirish muvaffaqiyatsiz: {username} nomli foydalanuvchi yoʻq',
        wrong_password: '{username} uchun kirish muvaffaqiyatsiz: parol notoʻgʻri',
        inactive: '{username} uchun kirish muvaffaqiyatsiz: hisob oʻchirilgan',
        other: '{username} uchun kirish muvaffaqiyatsiz'
      },
      subject: '{name}',
      entityId: 'ID {id}'
    }
  },
  base: {
    loading: 'Yuklanmoqda',
    qty: { increase: 'Koʻpaytirish', decrease: 'Kamaytirish', remove: 'Olib tashlash', value: 'Miqdor' },
    mic: {
      idle: 'Bosib turing va gapiring',
      recording: 'Qoʻyib yuborsangiz joʻnatiladi',
      sending: 'Yuborilmoqda',
      error: 'Yaxshi eshitilmadi. Yana bir marta ayting yoki yozib yuboring.',
      cancelHint: 'Bekor qilish uchun chetga suring',
      label: 'Ovozli buyurtma'
    }
  },
  gallery: {
    title: 'Komponentlar',
    buttons: 'Tugmalar',
    cards: 'Kartalar',
    stepper: 'Miqdor tanlagich',
    pills: 'Holat belgilari',
    money: 'Narxlar',
    empty: 'Boʻsh holat',
    mic: 'Mikrofon',
    primary: 'Asosiy',
    secondary: 'Ikkinchi darajali',
    quiet: 'Oddiy',
    danger: 'Xavfli',
    large: 'Katta',
    disabled: 'Oʻchirilgan',
    cardTitle: 'Karta sarlavhasi',
    cardBody: 'Kartaning matni shu yerda.',
    pillDone: 'Bor',
    pillAttention: 'Kam qoldi',
    pillDanger: 'Tugagan',
    pillInfo: 'Yigʻilmoqda',
    pillNeutral: 'Yangi',
    emptyText: 'Savatingiz hozircha boʻsh',
    emptyAction: 'Katalogga oʻtish',
    lastEvent: 'Oxirgi hodisa: {event}',
    none: 'yoʻq'
  }
}
