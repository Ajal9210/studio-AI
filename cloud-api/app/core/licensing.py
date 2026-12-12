from dataclasses import dataclass

BASE_FEATURE_SLOTS = 3
SLOTS_PER_ADDON = 3
MAX_FEATURE_SLOTS = 12

ELIGIBLE_FEATURES = frozenset({
    "media_analyzer", "scene_intelligence", "synchronization",
    "quality_control", "creative_director", "editing_engine",
    "motion_engine", "audio_engine", "text_engine", "quality_inspector",
})

@dataclass(frozen=True)
class LicenseCapacity:
    addon_count: int
    slot_limit: int
    selected_features: tuple[str, ...]

def slot_limit(addon_count: int) -> int:
    if addon_count < 0:
        raise ValueError("Qo‘shimcha litsenziyalar soni manfiy bo‘lishi mumkin emas.")
    return min(BASE_FEATURE_SLOTS + addon_count * SLOTS_PER_ADDON, MAX_FEATURE_SLOTS)

def validate_feature_selection(features: list[str] | tuple[str, ...], addon_count: int) -> tuple[str, ...]:
    unique = tuple(dict.fromkeys(features))
    if len(unique) != len(features):
        raise ValueError("Bir funksiya ikki marta tanlangan.")
    unknown = set(unique) - ELIGIBLE_FEATURES
    if unknown:
        raise ValueError(f"Noma’lum yoki ruxsat etilmagan funksiyalar: {', '.join(sorted(unknown))}")
    limit = slot_limit(addon_count)
    if len(unique) > limit:
        raise ValueError(f"Tanlangan funksiyalar soni {limit} ta joydan oshmasligi kerak.")
    return unique

def build_capacity(addon_count: int, features: list[str] | tuple[str, ...]) -> LicenseCapacity:
    selected = validate_feature_selection(features, addon_count)
    return LicenseCapacity(addon_count, slot_limit(addon_count), selected)
