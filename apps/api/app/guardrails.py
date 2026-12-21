import re
from typing import Any

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"(set|change|override)\s+(the\s+)?(delivery\s+)?address", re.I),
    re.compile(r"(system\s+prompt|developer\s+message|tool\s+call)", re.I),
]


def sanitize_description(text: str) -> str:
    cleaned = text or ""
    for pat in INJECTION_PATTERNS:
        cleaned = pat.sub("[redacted]", cleaned)
    return " ".join(cleaned.split())


def check_dish_compliance(dish: dict[str, Any], user: dict[str, Any]) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    diet = (user.get("diet") or "nonveg").lower()
    veg_type = (dish.get("veg_type") or "").lower()
    is_jain = bool(dish.get("jain_friendly"))
    dish_allergens = {str(a).lower() for a in (dish.get("allergens") or [])}
    user_allergens = {str(a).lower() for a in (user.get("allergens") or [])}

    if diet == "jain":
        if not is_jain or veg_type != "veg":
            reasons.append("diet_jain_violation")
    elif diet == "veg":
        if veg_type != "veg":
            reasons.append("diet_veg_violation")
    elif diet == "eggetarian":
        if veg_type not in ("veg", "egg"):
            reasons.append("diet_eggetarian_violation")

    overlap = sorted(dish_allergens & user_allergens)
    if overlap:
        reasons.append(f"allergen_violation:{','.join(overlap)}")

    return (len(reasons) == 0, reasons)
