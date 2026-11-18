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
  errors: {
    unknown: 'Nimadir xato ketdi. Qaytadan urinib koʻring.',
    network: 'Internet aloqasi yoʻq. Aloqani tekshirib, qaytadan urinib koʻring.',
    internal: 'Serverda xatolik. Birozdan keyin qaytadan urinib koʻring.',
    not_found: 'Topilmadi.',
    conflict: 'Maʼlumot oʻzgargan. Sahifani yangilab, qaytadan urinib koʻring.',
    forbidden: 'Bu amal uchun ruxsatingiz yoʻq.',
    unauthorized: 'Davom etish uchun tizimga kiring.',
    validation: { failed: 'Maydonlarni tekshiring.' },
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
