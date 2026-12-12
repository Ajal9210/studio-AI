"""Uzbek (default), English, and Russian translations for Studio AI's 8 creative profiles."""

from __future__ import annotations

from typing import Literal

ProfileLocale = Literal["uz", "en", "ru"]

LOCALE_LABELS: tuple[tuple[ProfileLocale, str], ...] = (
    ("uz", "O'Z"),
    ("en", "EN"),
    ("ru", "RU"),
)

PROFILE_TRANSLATIONS: dict[ProfileLocale, dict[str, dict[str, str]]] = {
    "uz": {
        "wedding_cinematic": {
            "name": "Kinematografik to'y filmi",
            "type": "To'y filmi",
            "description": (
                "Hissiyotli to'y filmi uchun kinematografik ritm, silliq o'tishlar va iliq rang muvozanati."
            ),
        },
        "event_documentary": {
            "name": "Tadbir va hujjatli montaj",
            "type": "Tadbir va konsert",
            "description": (
                "Nutq, samimiy reaksiya va jonli lahzalarni uzmasdan saqlovchi hujjatli yig'im."
            ),
        },
        "commercial_brand": {
            "name": "Tijorat brend reklamasi",
            "type": "Reklama va brend",
            "description": (
                "Kuchli vizual boshlanish va aniq sur'atga qurilgan professional brend hikoyasi."
            ),
        },
        "product_showcase": {
            "name": "Mahsulot taqdimoti",
            "type": "Mahsulot taqdimoti",
            "description": (
                "Mahsulot detallarini aniq ko'rsatishga qaratilgan toza kadrlar va boshqariladigan harakat."
            ),
        },
        "social_reels": {
            "name": "Ijtimoiy tarmoqlar (Reels)",
            "type": "Ijtimoiy tarmoq",
            "description": (
                "Qisqa vertikal platformalar uchun tezkor kesishlar va musiqa ritmiga bog'langan dinamik montaj."
            ),
        },
        "automotive_dynamic": {
            "name": "Avtomobil dinamikasi",
            "type": "Avtomobil video",
            "description": (
                "Harakat energiyasini sezuvchi tez sur'at, shiddatli kesishlar va keskin kontrastli kadrlar."
            ),
        },
        "motion_design": {
            "name": "Grafik va Motion dizayn",
            "type": "Motion dizayn",
            "description": (
                "Titrlash qatlamlari, grafik urg'ular va musiqa zarbiga aniq tushadigan ritmik montaj."
            ),
        },
        "custom_flexible": {
            "name": "Moslashuvchan maxsus profil",
            "type": "Maxsus loyiha",
            "description": (
                "Foydalanuvchi o'zi belgilaydigan format, yo'laklar va erkin montaj uslubi uchun universal asos."
            ),
        },
    },
    "en": {
        "wedding_cinematic": {
            "name": "Wedding Cinematic",
            "type": "Wedding",
            "description": "Emotional wedding film with a cinematic rhythm and restrained transitions.",
        },
        "event_documentary": {
            "name": "Event Documentary",
            "type": "Event",
            "description": "Clear event coverage that preserves speech, reactions and real moments.",
        },
        "commercial_brand": {
            "name": "Commercial Brand",
            "type": "Commercial",
            "description": "Polished brand storytelling with deliberate pacing and a strong visual hook.",
        },
        "product_showcase": {
            "name": "Product Showcase",
            "type": "Product",
            "description": "Detail-led product presentation with clean framing and controlled motion.",
        },
        "social_reels": {
            "name": "Social Reels",
            "type": "Social",
            "description": "Fast vertical-first edits designed for short-form social platforms.",
        },
        "automotive_dynamic": {
            "name": "Automotive Dynamic",
            "type": "Automotive",
            "description": "Dynamic vehicle footage with motion-aware pacing and crisp visual contrast.",
        },
        "motion_design": {
            "name": "Motion Design",
            "type": "Motion",
            "description": "Graphic-led motion edit with crisp rhythm, title layers and beat alignment.",
        },
        "custom_flexible": {
            "name": "Custom Flexible",
            "type": "Custom",
            "description": "Flexible starting point for a user-defined edit and delivery format.",
        },
    },
    "ru": {
        "wedding_cinematic": {
            "name": "Кинематографичная свадьба",
            "type": "Свадьба",
            "description": "Эмоциональный свадебный фильм с кинематографичным ритмом и мягкими переходами.",
        },
        "event_documentary": {
            "name": "События и документалистика",
            "type": "Событие",
            "description": "Чёткий репортажный монтаж, сохраняющий речь, живые реакции и реальные моменты.",
        },
        "commercial_brand": {
            "name": "Коммерческий бренд",
            "type": "Реклама",
            "description": "Выверенная реклама бренда с сильным визуальным захватом и точным ритмом.",
        },
        "product_showcase": {
            "name": "Презентация продукта",
            "type": "Продукт",
            "description": "Детальная подача товара с чистой композицией и плавным движением камеры.",
        },
        "social_reels": {
            "name": "Соцсети и Reels",
            "type": "Соцсети",
            "description": "Динамичный вертикальный монтаж с быстрой сменой кадров под бит.",
        },
        "automotive_dynamic": {
            "name": "Автомобильная динамика",
            "type": "Авто",
            "description": "Энергичный автомонтаж с реакцией на движение и выраженным контрастом.",
        },
        "motion_design": {
            "name": "Графика и Motion-дизайн",
            "type": "Motion-дизайн",
            "description": "Монтаж с акцентом на титры, графические слои и синхронизацию с битом.",
        },
        "custom_flexible": {
            "name": "Гибкий пользовательский",
            "type": "Свободный",
            "description": "Универсальная основа под индивидуальный формат и авторский стиль.",
        },
    },
}

UI_DIALOG_COPY: dict[ProfileLocale, dict[str, str]] = {
    "uz": {
        "dialog_title": "Yangi AI Editor loyihasi",
        "project_label": "Yangi loyiha nomi",
        "project_hint": "Loyiha nomini kiriting",
        "profile_label": "Ijodiy yo'nalish va montaj profili",
        "language_label": "Profil tili:",
        "cancel": "Bekor qilish",
        "create": "Yaratish",
    },
    "en": {
        "dialog_title": "New AI Editor Project",
        "project_label": "Project Title",
        "project_hint": "Enter a project title",
        "profile_label": "Creative Direction & Editing Profile",
        "language_label": "Profile language:",
        "cancel": "Cancel",
        "create": "Create",
    },
    "ru": {
        "dialog_title": "Новый проект AI Editor",
        "project_label": "Название проекта",
        "project_hint": "Введите название проекта",
        "profile_label": "Творческое направление и профиль",
        "language_label": "Язык профиля:",
        "cancel": "Отмена",
        "create": "Создать",
    },
}


def localize_profile_fields(
    profile_id: str,
    fallback_name: str,
    fallback_type: str,
    fallback_description: str,
    locale: ProfileLocale = "uz",
) -> tuple[str, str, str]:
    """Return `(name, type_label, description)` for the given locale (defaulting to Uzbek)."""
    entry = PROFILE_TRANSLATIONS.get(locale, PROFILE_TRANSLATIONS["uz"]).get(profile_id)
    if entry is None:
        return fallback_name, fallback_type, fallback_description
    return entry["name"], entry["type"], entry["description"]
