import { useCallback, useEffect, useState } from 'react';
import type { StudioAiProfile } from '../types/studio';

export type ProfileLocale = 'uz' | 'en' | 'ru';

const LOCALE_STORAGE_KEY = 'studio-ai-profile-locale';
const LOCALE_EVENT_NAME = 'studio-ai-locale-change';

export const LOCALE_OPTIONS: ReadonlyArray<{ id: ProfileLocale; label: string; title: string }> = [
  { id: 'uz', label: 'O‘Z', title: 'O‘zbekcha' },
  { id: 'en', label: 'EN', title: 'English' },
  { id: 'ru', label: 'RU', title: 'Русский' },
];

function normalizeLocale(raw: string | null | undefined): ProfileLocale {
  if (raw === 'en' || raw === 'ru' || raw === 'uz') return raw;
  return 'uz';
}

export function readSavedProfileLocale(): ProfileLocale {
  if (typeof window === 'undefined') return 'uz';
  try {
    return normalizeLocale(window.localStorage.getItem(LOCALE_STORAGE_KEY));
  } catch {
    return 'uz';
  }
}

export function useProfileLocale(): [ProfileLocale, (next: ProfileLocale) => void] {
  const [locale, setLocaleState] = useState<ProfileLocale>(readSavedProfileLocale);

  useEffect(() => {
    const onCustom = (evt: Event) => {
      const detail = (evt as CustomEvent<ProfileLocale>).detail;
      setLocaleState(normalizeLocale(detail));
    };
    const onStorage = (evt: StorageEvent) => {
      if (evt.key === LOCALE_STORAGE_KEY) {
        setLocaleState(normalizeLocale(evt.newValue));
      }
    };
    window.addEventListener(LOCALE_EVENT_NAME, onCustom);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener(LOCALE_EVENT_NAME, onCustom);
      window.removeEventListener('storage', onStorage);
    };
  }, []);

  const setLocale = useCallback((next: ProfileLocale) => {
    const clean = normalizeLocale(next);
    setLocaleState(clean);
    try {
      window.localStorage.setItem(LOCALE_STORAGE_KEY, clean);
    } catch {
      // Ignore storage quota errors.
    }
    window.dispatchEvent(new CustomEvent<ProfileLocale>(LOCALE_EVENT_NAME, { detail: clean }));
  }, []);

  return [locale, setLocale];
}

interface ProfileCopy {
  name: string;
  description: string;
  alt: string;
}

const PROFILE_COPY: Record<ProfileLocale, Record<string, ProfileCopy>> = {
  uz: {
    wedding_cinematic: {
      name: 'Kinematografik to‘y filmi',
      description:
        'Hissiyotli to‘y filmi uchun kinematografik ritm, silliq o‘tishlar va iliq rang muvozanati.',
      alt: 'Kinematografik to‘y filmi — quyosh botishidagi klassik hovlida to‘y kadri',
    },
    event_documentary: {
      name: 'Tadbir va hujjatli montaj',
      description:
        'Nutq, samimiy reaksiya va jonli lahzalarni uzmasdan aniq ketma-ketlikda saqlovchi hujjatli yig‘im.',
      alt: 'Tadbir va hujjatli montaj — sahna ortidan kino kamerasi bilan olingan konsert kadri',
    },
    commercial_brand: {
      name: 'Tijorat brend reklamasi',
      description:
        'Kuchli vizual boshlanish va aniq sur’atga qurilgan professional brend hikoyasi.',
      alt: 'Tijorat brend reklamasi — tosh ustidagi soat va studiya kompozitsiyasi',
    },
    product_showcase: {
      name: 'Mahsulot taqdimoti',
      description:
        'Mahsulot detallarini aniq ko‘rsatishga qaratilgan toza kadrlar va boshqariladigan kamera harakati.',
      alt: 'Mahsulot taqdimoti — qora tosh ustidagi soat va quloqchinlar studiya kadri',
    },
    social_reels: {
      name: 'Ijtimoiy tarmoqlar (Reels)',
      description:
        'Qisqa vertikal platformalar uchun tezkor kesishlar va musiqa ritmiga bog‘langan dinamik montaj.',
      alt: 'Ijtimoiy tarmoqlar (Reels) — shahar ko‘chasida gimbal bilan olingan vertikal kadr',
    },
    automotive_dynamic: {
      name: 'Avtomobil dinamikasi',
      description:
        'Harakat energiyasini sezuvchi tez sur’at, shiddatli kesishlar va keskin kontrastli avtomobil kadrlari.',
      alt: 'Avtomobil dinamikasi — nam tog‘ yo‘lida harakatlanayotgan kupe kadri',
    },
    motion_design: {
      name: 'Grafik va Motion dizayn',
      description:
        'Titrlash qatlamlari, grafik urg‘ular va musiqa zarbiga aniq tushadigan ritmik montaj.',
      alt: 'Grafik va Motion dizayn — montaj monitoridagi keyframe egri chiziqlari',
    },
    custom_flexible: {
      name: 'Moslashuvchan maxsus profil',
      description:
        'Foydalanuvchi o‘zi belgilaydigan format, yo‘laklar va erkin montaj uslubi uchun universal asos.',
      alt: 'Moslashuvchan maxsus profil — kino obyektivlar va modulli studiya maydoni',
    },
  },
  en: {
    wedding_cinematic: {
      name: 'Wedding Cinematic',
      description:
        'Emotional wedding film with a cinematic rhythm, restrained transitions, and warm color balance.',
      alt: 'Wedding Cinematic — sunset garden film frame shot on cinema camera',
    },
    event_documentary: {
      name: 'Event Documentary',
      description:
        'Clear event coverage that preserves speeches, genuine reactions, and real moments cleanly.',
      alt: 'Event Documentary — backstage cinema camera filming live stage atmosphere',
    },
    commercial_brand: {
      name: 'Commercial Brand',
      description:
        'Polished brand storytelling with deliberate pacing, studio sheen, and a strong visual hook.',
      alt: 'Commercial Brand — studio luxury watch and sculpted ceramic tabletop shot',
    },
    product_showcase: {
      name: 'Product Showcase',
      description:
        'Detail-led product presentation with crisp macro framing and controlled motion.',
      alt: 'Product Showcase — wristwatch and studio headphones lit on dark slate',
    },
    social_reels: {
      name: 'Social Reels',
      description:
        'Fast vertical-first edits engineered for short-form social platforms and immediate retention.',
      alt: 'Social Reels — vertical gimbal creator filming on city street at golden hour',
    },
    automotive_dynamic: {
      name: 'Automotive Dynamic',
      description:
        'Dynamic vehicle footage with motion-aware pacing, whip transitions, and crisp visual contrast.',
      alt: 'Automotive Dynamic — sleek coupe cornering wet mountain road at dusk',
    },
    motion_design: {
      name: 'Motion Design',
      description:
        'Graphic-led motion edit with crisp rhythm, structured title layers, and beat alignment.',
      alt: 'Motion Design — keyframe spline editor and color control panel in edit bay',
    },
    custom_flexible: {
      name: 'Custom Flexible',
      description:
        'Flexible starting foundation for a user-defined editing structure and delivery format.',
      alt: 'Custom Flexible — cinema prime lenses and modular studio rig setup',
    },
  },
  ru: {
    wedding_cinematic: {
      name: 'Кинематографичная свадьба',
      description:
        'Эмоциональный свадебный фильм с кинематографичным ритмом, мягкими переходами и тёплой палитрой.',
      alt: 'Кинематографичная свадьба — кадр на закате в классическом саду',
    },
    event_documentary: {
      name: 'События и документалистика',
      description:
        'Чёткий репортажный монтаж, бережно сохраняющий речь, живые реакции и атмосферу момента.',
      alt: 'События и документалистика — съёмка за кулисами концертной сцены',
    },
    commercial_brand: {
      name: 'Коммерческий бренд',
      description:
        'Выверенная реклама бренда с сильным визуальным захватом и точным ритмом повествования.',
      alt: 'Коммерческий бренд — студийная съёмка часов и предметной композиции',
    },
    product_showcase: {
      name: 'Презентация продукта',
      description:
        'Детальная подача товара с чистой композицией и плавным контролируемым движением камеры.',
      alt: 'Презентация продукта — часы и наушники на тёмном сланце в студии',
    },
    social_reels: {
      name: 'Соцсети и Reels',
      description:
        'Динамичный вертикальный монтаж с быстрой сменой кадров под бит для коротких платформ.',
      alt: 'Соцсети и Reels — вертикальная съёмка на стабилизатор в городе',
    },
    automotive_dynamic: {
      name: 'Автомобильная динамика',
      description:
        'Энергичный автомонтаж с реакцией на движение, резкими переходами и выраженным контрастом.',
      alt: 'Автомобильная динамика — купе на мокром горном серпантине на закате',
    },
    motion_design: {
      name: 'Графика и Motion-дизайн',
      description:
        'Монтаж с акцентом на титры, графические слои и точную синхронизацию с музыкальным ритмом.',
      alt: 'Графика и Motion-дизайн — кривые ключевых кадров на монтажном мониторе',
    },
    custom_flexible: {
      name: 'Гибкий пользовательский',
      description:
        'Универсальная основа под индивидуальный формат, структуру дорожек и авторский стиль.',
      alt: 'Гибкий пользовательский — набор кинообъективов и модульный студийный сетап',
    },
  },
};

const PROJECT_TYPE_LABELS: Record<ProfileLocale, Record<string, string>> = {
  uz: {
    wedding: 'To‘y filmi',
    event: 'Tadbir va konsert',
    commercial: 'Reklama va brend',
    product: 'Mahsulot taqdimoti',
    social: 'Ijtimoiy tarmoq (Reels)',
    automotive: 'Avtomobil video',
    motion: 'Motion dizayn',
    custom: 'Maxsus loyiha',
  },
  en: {
    wedding: 'Wedding',
    event: 'Event',
    commercial: 'Commercial',
    product: 'Product',
    social: 'Social Media',
    automotive: 'Automotive',
    motion: 'Motion Design',
    custom: 'Custom',
  },
  ru: {
    wedding: 'Свадьба',
    event: 'Событие',
    commercial: 'Реклама',
    product: 'Продукт',
    social: 'Соцсети',
    automotive: 'Авто',
    motion: 'Motion-дизайн',
    custom: 'Свободный',
  },
};

const COLOR_LOOK_LABELS: Record<ProfileLocale, Record<string, string>> = {
  uz: {
    warm_cinematic: 'Iliq kinematografik tus',
    natural: 'Tabiiy real rang',
    brand_clean: 'Toza tijorat rangi',
    studio_clean: 'Aniq studiya rangi',
    vivid_social: 'Yorqin ijtimoiy rang',
    contrast_automotive: 'Keskin avtomobil kontrasti',
    motion_vibrant: 'Boy grafik rang',
    neutral: 'Neytral boshlang‘ich rang',
  },
  en: {
    warm_cinematic: 'Warm cinematic',
    natural: 'Natural clean',
    brand_clean: 'Brand clean',
    studio_clean: 'Studio clean',
    vivid_social: 'Vivid social',
    contrast_automotive: 'High-contrast auto',
    motion_vibrant: 'Motion vibrant',
    neutral: 'Neutral baseline',
  },
  ru: {
    warm_cinematic: 'Тёплый кинооттенок',
    natural: 'Естественный цвет',
    brand_clean: 'Чистый рекламный',
    studio_clean: 'Студийный чистый',
    vivid_social: 'Насыщенный соцсети',
    contrast_automotive: 'Контрастный авто-лук',
    motion_vibrant: 'Яркий графический',
    neutral: 'Нейтральный базовый',
  },
};

const CUT_ON_LABELS: Record<ProfileLocale, Record<string, string>> = {
  uz: {
    downbeat: 'Musiqaning kuchli hissasi (Downbeat)',
    beat: 'Musiqa ritmi (Beat)',
    speech_pause: 'Nutq pauzasi',
    motion_peak: 'Harakat cho‘qqisi',
    keyframe: 'Asosiy kadr',
    scene_change: 'Sahna almashinuvi',
    manual: 'Qo‘lda / Erkin kesish',
  },
  en: {
    downbeat: 'Music downbeat',
    beat: 'Music beat',
    speech_pause: 'Speech pause',
    motion_peak: 'Motion peak',
    keyframe: 'Keyframe',
    scene_change: 'Scene change',
    manual: 'Manual / Flexible cut',
  },
  ru: {
    downbeat: 'Сильная доля музыки',
    beat: 'Музыкальный бит',
    speech_pause: 'Пауза в речи',
    motion_peak: 'Пик движения',
    keyframe: 'Ключевой кадр',
    scene_change: 'Смена сцены',
    manual: 'Ручной / Свободный срез',
  },
};

const TRANSITION_LABELS: Record<ProfileLocale, Record<string, string>> = {
  uz: {
    dissolve: 'Silliq erish (Dissolve)',
    cut: 'To‘g‘ridan-to‘g‘ri kesish (Cut)',
    whip_pan: 'Tezkor siljish (Whip Pan)',
    fade_black: 'Qoraga so‘nish',
    fade_white: 'Oqqa so‘nish',
  },
  en: {
    dissolve: 'Cross dissolve',
    cut: 'Hard cut',
    whip_pan: 'Whip pan',
    fade_black: 'Fade to black',
    fade_white: 'Fade to white',
  },
  ru: {
    dissolve: 'Плавный наплыв (Dissolve)',
    cut: 'Прямая склейка (Cut)',
    whip_pan: 'Смазанный пролёт (Whip Pan)',
    fade_black: 'Затемнение в чёрный',
    fade_white: 'Вспышка в белый',
  },
};

const ANALYSIS_MODULE_LABELS: Record<ProfileLocale, Record<string, string>> = {
  uz: {
    scene_detection: 'Sahna aniqlash',
    quality_scoring: 'Sifat baholash',
    camera_sync: 'Kameralar sinxronizatsiyasi',
  },
  en: {
    scene_detection: 'Scene detection',
    quality_scoring: 'Quality scoring',
    camera_sync: 'Multi-cam sync',
  },
  ru: {
    scene_detection: 'Поиск сцен',
    quality_scoring: 'Оценка качества',
    camera_sync: 'Синхронизация камер',
  },
};

const TIMELINE_TRACK_LABELS: Record<ProfileLocale, Record<string, string>> = {
  uz: {
    MAIN_VIDEO: 'Asosiy video (V1)',
    BROLL: 'Qo‘shimcha kadrlar (B-Roll)',
    OVERLAY: 'Ustki qatlam (Overlay)',
    TITLE: 'Sarlavha va titr (Title)',
    ORIGINAL_AUDIO: 'Asl ovoz',
    VOICEOVER: 'Suxandon ovozi',
    MUSIC: 'Musiqa',
    SFX: 'Ovoz effektlari (SFX)',
  },
  en: {
    MAIN_VIDEO: 'Main Video',
    BROLL: 'B-Roll',
    OVERLAY: 'Overlay',
    TITLE: 'Title',
    ORIGINAL_AUDIO: 'Original Audio',
    VOICEOVER: 'Voiceover',
    MUSIC: 'Music',
    SFX: 'SFX',
  },
  ru: {
    MAIN_VIDEO: 'Основное видео',
    BROLL: 'Перебивки (B-Roll)',
    OVERLAY: 'Наложение (Overlay)',
    TITLE: 'Титры (Title)',
    ORIGINAL_AUDIO: 'Оригинальный звук',
    VOICEOVER: 'Голос за кадром',
    MUSIC: 'Музыка',
    SFX: 'Звуковые эффекты',
  },
};

const CAPABILITY_LABELS: Record<ProfileLocale, Record<string, string>> = {
  uz: {
    'profile.wedding': 'To‘y filmi profili (AI Wedding)',
    'profile.commercial': 'Reklama profili (AI Commercial)',
    'profile.product': 'Mahsulot taqdimoti profili (AI Product)',
    'profile.social': 'Ijtimoiy tarmoqlar profili (AI Reels)',
    'profile.automotive': 'Avtomobil dinamikasi profili (AI Auto)',
    'profile.motion': 'Motion dizayn profili (AI Motion)',
    'profile.events': 'Tadbir va konsert profili (AI Events)',
    'profile.custom': 'Moslashuvchan maxsus profil (AI Custom)',
    'engine.multicam_sync': 'Ko‘p kamerali audio sinxronizatsiya',
    'engine.subtitles_trilingual': 'Subtitrlar (O‘Z / RU / EN)',
    'engine.color_grading': 'Rang uslubi dvigateli',
    'engine.creative_memory': 'Gibrid ijodiy xotira',
  },
  en: {
    'profile.wedding': 'AI Wedding',
    'profile.commercial': 'AI Commercial',
    'profile.product': 'AI Product',
    'profile.social': 'AI Social Media',
    'profile.automotive': 'AI Automotive',
    'profile.motion': 'AI Motion Design',
    'profile.events': 'AI Events',
    'profile.custom': 'AI Custom',
    'engine.multicam_sync': 'Multi-Cam Audio Sync',
    'engine.subtitles_trilingual': 'Subtitles (UZ/RU/EN)',
    'engine.color_grading': 'Color Look Engine',
    'engine.creative_memory': 'Hybrid Creative Memory',
  },
  ru: {
    'profile.wedding': 'Профиль: Свадебный фильм',
    'profile.commercial': 'Профиль: Коммерческий бренд',
    'profile.product': 'Профиль: Презентация продукта',
    'profile.social': 'Профиль: Соцсети и Reels',
    'profile.automotive': 'Профиль: Автомобильная динамика',
    'profile.motion': 'Профиль: Графика и Motion',
    'profile.events': 'Профиль: События и концерты',
    'profile.custom': 'Профиль: Свободный шаблон',
    'engine.multicam_sync': 'Мультикам аудио-синхронизация',
    'engine.subtitles_trilingual': 'Субтитры (UZ / RU / EN)',
    'engine.color_grading': 'Движок цветокоррекции',
    'engine.creative_memory': 'Гибридная творческая память',
  },
};

const PROFILE_UI_STRINGS: Record<
  ProfileLocale,
  {
    homeSectionTitle: string;
    homeSectionBody: string;
    homeAllLink: string;
    productsTitle: string;
    productsBody: string;
    filterAll: string;
    filterHorizontal: string;
    filterVertical: string;
    filterMusic: string;
    secShort: string;
    fpsUnit: string;
    fieldResolution: string;
    fieldRatioFps: string;
    fieldShotLen: string;
    fieldCutOn: string;
    fieldTransition: string;
    fieldMusicSync: string;
    fieldColorLook: string;
    fieldAnalysisModules: string;
    fieldTimelineTracks: string;
    musicActive: string;
    musicOptional: string;
    musicSyncedSuffix: string;
    calcCreditsBtn: string;
    portalProfilesTitle: string;
    portalProfilesSubtitle: string;
    portalYamlBtn: string;
    portalFieldResolution: string;
    portalFieldFps: string;
    portalFieldShotLen: string;
    portalFieldCutOn: string;
    portalFieldTransition: string;
    portalFieldColorLook: string;
    capCategoryProfile: string;
    capCategoryEngine: string;
    pricingPickTitle: string;
    workspaceProfileLabel: string;
    workspaceSelectedProfile: string;
    workspaceColProfile: string;
    licensesCapsTitle: string;
  }
> = {
  uz: {
    homeSectionTitle: 'Har bir janr uchun bitta yadro, aniq ritm',
    homeSectionBody:
      'To‘y filmlaridan tortib reklama, avtomobil va yirik tadbirlargacha — barcha 8 ta profil yagona AI Core qoidalari va shaxsiy ijodiy xotiraga tayanadi.',
    homeAllLink: 'Barcha 8 ta profil',
    productsTitle: '8 ta AI montaj profili',
    productsBody:
      'Har bir profilning kadr o‘lchami, kesish ritmi, o‘tish uslubi va timeline yo‘laklarini tanlab ko‘ring.',
    filterAll: 'Barchasi',
    filterHorizontal: '16:9',
    filterVertical: '9:16',
    filterMusic: 'Musiqaga mos',
    secShort: 'soniya',
    fpsUnit: 'kadr/s',
    fieldResolution: 'Kadr o‘lchami',
    fieldRatioFps: 'Nisbat va tezlik',
    fieldShotLen: 'Kadr uzunligi',
    fieldCutOn: 'Kesish mezoni',
    fieldTransition: 'O‘tish turi',
    fieldMusicSync: 'Musiqa sinxroni',
    fieldColorLook: 'Rang uslubi',
    fieldAnalysisModules: 'Tahlil modullari',
    fieldTimelineTracks: 'Timeline yo‘laklari',
    musicActive: 'Faol',
    musicOptional: 'Ixtiyoriy',
    musicSyncedSuffix: 'musiqaga mos',
    calcCreditsBtn: 'AI kredit sarfini hisoblash',
    portalProfilesTitle: '8 ta montaj profili',
    portalProfilesSubtitle:
      'Parametrlarni ko‘rish uchun profilni tanlang. Manba: configs/creative_profiles.yaml',
    portalYamlBtn: 'YAML faylni ochish',
    portalFieldResolution: 'Kadr o‘lchami',
    portalFieldFps: 'Kadr tezligi',
    portalFieldShotLen: 'Kadr davomiyligi',
    portalFieldCutOn: 'Kesish nuqtasi',
    portalFieldTransition: 'O‘tish turi',
    portalFieldColorLook: 'Rang uslubi',
    capCategoryProfile: 'Montaj profili',
    capCategoryEngine: 'AI Core moduli',
    pricingPickTitle: 'O‘zingizga kerakli funksiyalarni sinab tanlang',
    workspaceProfileLabel: 'Montaj profili',
    workspaceSelectedProfile: 'Tanlangan profil',
    workspaceColProfile: 'Profil',
    licensesCapsTitle: 'Faol funksiyalarni tanlash',
  },
  en: {
    homeSectionTitle: 'One AI core, tailored rhythm for every genre',
    homeSectionBody:
      'From wedding cinema to brand commercials, automotive shoots, and live events — all 8 profiles run on unified AI Core rules and your personal creative memory.',
    homeAllLink: 'All 8 profiles',
    productsTitle: '8 AI Editing Profiles',
    productsBody:
      'Inspect every profile’s resolution, cutting rhythm, transitions, color look, and timeline tracks.',
    filterAll: 'All',
    filterHorizontal: '16:9',
    filterVertical: '9:16',
    filterMusic: 'Music synced',
    secShort: 'sec',
    fpsUnit: 'fps',
    fieldResolution: 'Resolution',
    fieldRatioFps: 'Aspect & FPS',
    fieldShotLen: 'Shot duration',
    fieldCutOn: 'Cut trigger',
    fieldTransition: 'Transition',
    fieldMusicSync: 'Music sync',
    fieldColorLook: 'Color look',
    fieldAnalysisModules: 'Analysis modules',
    fieldTimelineTracks: 'Timeline tracks',
    musicActive: 'Active',
    musicOptional: 'Optional',
    musicSyncedSuffix: 'music synced',
    calcCreditsBtn: 'Calculate AI credit usage',
    portalProfilesTitle: '8 Editing Profiles',
    portalProfilesSubtitle:
      'Select a profile to inspect its parameters. Source: configs/creative_profiles.yaml',
    portalYamlBtn: 'Open YAML file',
    portalFieldResolution: 'Resolution',
    portalFieldFps: 'Frame rate',
    portalFieldShotLen: 'Shot duration',
    portalFieldCutOn: 'Cut trigger',
    portalFieldTransition: 'Transition type',
    portalFieldColorLook: 'Color look',
    capCategoryProfile: 'Editing profile',
    capCategoryEngine: 'AI Core module',
    pricingPickTitle: 'Preview and select the modules you need',
    workspaceProfileLabel: 'Editing profile',
    workspaceSelectedProfile: 'Selected profile',
    workspaceColProfile: 'Profile',
    licensesCapsTitle: 'Select active modules',
  },
  ru: {
    homeSectionTitle: 'Единое ядро и точный ритм для каждого жанра',
    homeSectionBody:
      'От свадебного кино до рекламы, автосъёмки и крупных событий — все 8 профилей работают на единых правилах AI Core и вашей творческой памяти.',
    homeAllLink: 'Все 8 профилей',
    productsTitle: '8 AI-профилей монтажа',
    productsBody:
      'Изучите разрешение, ритм склейки, переходы, цветокоррекцию и структуру дорожек каждого профиля.',
    filterAll: 'Все',
    filterHorizontal: '16:9',
    filterVertical: '9:16',
    filterMusic: 'По музыке',
    secShort: 'сек',
    fpsUnit: 'кадр/с',
    fieldResolution: 'Разрешение',
    fieldRatioFps: 'Формат и FPS',
    fieldShotLen: 'Длина кадра',
    fieldCutOn: 'Триггер склейки',
    fieldTransition: 'Тип перехода',
    fieldMusicSync: 'Синхрон с музыкой',
    fieldColorLook: 'Цветовой стиль',
    fieldAnalysisModules: 'Модули анализа',
    fieldTimelineTracks: 'Дорожки таймлайна',
    musicActive: 'Активна',
    musicOptional: 'Опционально',
    musicSyncedSuffix: 'под музыку',
    calcCreditsBtn: 'Рассчитать расход AI-кредитов',
    portalProfilesTitle: '8 профилей монтажа',
    portalProfilesSubtitle:
      'Выберите профиль для просмотра параметров. Источник: configs/creative_profiles.yaml',
    portalYamlBtn: 'Открыть YAML-файл',
    portalFieldResolution: 'Разрешение',
    portalFieldFps: 'Частота кадров',
    portalFieldShotLen: 'Длительность кадра',
    portalFieldCutOn: 'Точка склейки',
    portalFieldTransition: 'Тип перехода',
    portalFieldColorLook: 'Цветовой стиль',
    capCategoryProfile: 'Профиль монтажа',
    capCategoryEngine: 'Модуль AI Core',
    pricingPickTitle: 'Выберите нужные модули для вашего тарифа',
    workspaceProfileLabel: 'Профиль монтажа',
    workspaceSelectedProfile: 'Выбранный профиль',
    workspaceColProfile: 'Профиль',
    licensesCapsTitle: 'Выбор активных модулей',
  },
};

export function getProfileUi(locale: ProfileLocale) {
  return PROFILE_UI_STRINGS[locale];
}

export function getLocalizedProfile(profile: StudioAiProfile, locale: ProfileLocale) {
  const copy = PROFILE_COPY[locale]?.[profile.id];
  return {
    name: copy?.name || profile.name,
    description: copy?.description || profile.description,
    alt: copy?.alt || `${profile.name} (${profile.aspectRatio})`,
    projectType: PROJECT_TYPE_LABELS[locale]?.[profile.projectType] || profile.projectType,
    colorLook: COLOR_LOOK_LABELS[locale]?.[profile.colorLook] || profile.colorLook,
    cutOn: CUT_ON_LABELS[locale]?.[profile.cutOn] || profile.cutOn,
    transition: TRANSITION_LABELS[locale]?.[profile.transition] || profile.transition,
    analysisModules: profile.analysisModules.map(
      (mod) => ANALYSIS_MODULE_LABELS[locale]?.[mod] || mod,
    ),
    timelineTracks: profile.timelineTracks.map(
      (track) => TIMELINE_TRACK_LABELS[locale]?.[track] || track,
    ),
  };
}

export function getLocalizedProfileName(
  profileId: string,
  fallbackName: string,
  locale: ProfileLocale,
): string {
  return PROFILE_COPY[locale]?.[profileId]?.name || fallbackName;
}

export function getLocalizedCapabilityLabel(
  capId: string,
  fallbackLabel: string,
  locale: ProfileLocale,
): string {
  return CAPABILITY_LABELS[locale]?.[capId] || fallbackLabel;
}
