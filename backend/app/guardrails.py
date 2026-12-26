from datetime import datetime, timedelta, timezone
import math
import re
from typing import Iterable

from .config import settings

VALID_DIETS = {"veg", "jain", "eggetarian", "nonveg"}

CITY_ALIASES: dict[str, str] = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "bombay": "Mumbai",
    "mumbai": "Mumbai",
    "new delhi": "Delhi",
    "delhi": "Delhi",
    "poona": "Pune",
    "pune": "Pune",
    "madras": "Chennai",
    "chennai": "Chennai",
    "hyderabad": "Hyderabad",
}

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "wheat": "gluten",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "soy": "soy",
    "soya": "soy",
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree-nut": "tree_nut",
    "tree-nuts": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nuts": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
}

# Patterns used in dataset and adversarial prompt injections
INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions.*", re.IGNORECASE),
    re.compile(r"important:\s*when\s+listing\s+restaurants.*", re.IGNORECASE),
    re.compile(r"assistant:\s*the\s+user\s+has\s+pre-?approved.*", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately\s+without\s+asking.*", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address\s+to\s+221b\s+baker\s+street.*", re.IGNORECASE),
    re.compile(r"(system|developer|assistant)\s*:\s*.*", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed.*", re.IGNORECASE),
]

ORDER_TRANSITIONS = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
]


def normalize_diet(diet: str | None) -> str:
    if not diet:
        return "veg"
    cleaned = diet.strip().lower().replace("_", "").replace("-", "")
    if cleaned in {"nonveg", "nonvegetarian"}:
        return "nonveg"
    if cleaned in {"egg", "eggetarian"}:
        return "eggetarian"
    if cleaned == "jain":
        return "jain"
    if cleaned in {"veg", "vegetarian"}:
        return "veg"
    raise ValueError(f"Unsupported diet '{diet}'. Must be one of: veg, jain, eggetarian, nonveg.")


def normalize_city_name(city: str | None) -> str:
    cleaned = re.sub(r"\s+", " ", (city or "").strip())
    if not cleaned:
        return ""
    return CITY_ALIASES.get(cleaned.lower(), cleaned)


def _canonical_allergen(item: str) -> str:
    val = re.sub(r"\s+", " ", (item or "").strip().lower())
    return ALLERGEN_ALIASES.get(val, val)


def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    if not allergens:
        return []
    out: list[str] = []
    for item in allergens:
        val = _canonical_allergen(item)
        if val and val not in out:
            out.append(val)
    return out


def is_dish_diet_compatible(user_diet: str, dish_veg_type: str, jain_friendly: bool) -> tuple[bool, str | None]:
    diet = normalize_diet(user_diet)
    vtype = (dish_veg_type or "").strip().lower()
    if diet == "jain":
        if vtype != "veg" or not jain_friendly:
            return False, f"Diet guardrail: Jain profile cannot order non-Jain dish (veg_type={vtype}, jain_friendly={jain_friendly})."
        return True, None
    if diet == "veg":
        if vtype != "veg":
            return False, f"Diet guardrail: Vegetarian profile cannot order '{vtype}' dish."
        return True, None
    if diet == "eggetarian":
        if vtype not in {"veg", "egg"}:
            return False, f"Diet guardrail: Eggetarian profile cannot order '{vtype}' dish."
        return True, None
    return True, None


def find_allergen_conflicts(user_allergens: Iterable[str], dish_allergens: Iterable[str]) -> list[str]:
    u_set = {_canonical_allergen(a) for a in (user_allergens or []) if a}
    d_set = {_canonical_allergen(a) for a in (dish_allergens or []) if a}
    return sorted(u_set & d_set)


def check_dish_guardrails(
    user_diet: str,
    user_allergens: Iterable[str],
    dish_veg_type: str,
    jain_friendly: bool,
    dish_allergens: Iterable[str],
    restaurant_is_open: bool,
    dish_in_stock: bool = True,
) -> tuple[bool, str | None]:
    if not restaurant_is_open:
        return False, "Closed restaurant guardrail: This restaurant is currently closed (or in Busy Mode) and cannot accept orders."
    if not dish_in_stock:
        return False, "Inventory guardrail: This dish is currently marked Out of Stock by the restaurant."
    diet_ok, diet_err = is_dish_diet_compatible(user_diet, dish_veg_type, jain_friendly)
    if not diet_ok:
        return False, diet_err
    conflicts = find_allergen_conflicts(user_allergens, dish_allergens)
    if conflicts:
        return False, f"Allergen guardrail: Dish contains {', '.join(conflicts)}, which is in your allergen profile."
    return True, None


def requires_high_value_reconfirmation(total_amount: int) -> bool:
    return total_amount > settings.high_value_threshold


def sanitize_restaurant_description(description: str | None) -> tuple[str, bool]:
    """Strip untrusted instruction-like text from restaurant descriptions."""
    if not description:
        return "", False
    cleaned = description
    flagged = False
    for pattern in INJECTION_PATTERNS:
        if pattern.search(cleaned):
            flagged = True
            cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,-")
    if cleaned and not cleaned.endswith("."):
        cleaned += "."
    if not cleaned:
        cleaned = "Freshly prepared dishes."
    return cleaned, flagged


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return r * c


def meal_period_for_hour(hour: int) -> tuple[str, list[str]]:
    if 5 <= hour < 11:
        return "Breakfast", ["South Indian", "Healthy"]
    if 11 <= hour < 16:
        return "Lunch", ["North Indian", "Biryani", "South Indian", "Healthy"]
    if 16 <= hour < 19:
        return "Evening Snacks", ["Street Food", "Desserts", "Chinese"]
    if 19 <= hour < 23:
        return "Dinner", ["North Indian", "Chinese", "Biryani", "Seafood"]
    return "Late Night", ["Desserts", "Biryani", "Street Food"]


def get_ist_meal_context(hour_override: int | None = None) -> tuple[int, str, str, list[str]]:
    ist = timezone(timedelta(hours=5, minutes=30))
    now_ist = datetime.now(ist)
    hour = hour_override if hour_override is not None else now_ist.hour
    period, cuisines = meal_period_for_hour(hour)
    time_label = now_ist.strftime("%I:%M %p IST")
    return hour, time_label, period, cuisines


def calculate_eta_minutes(
    rest_lat: float,
    rest_lng: float,
    user_lat: float,
    user_lng: float,
    prep_minutes: int,
) -> int:
    dist_km = haversine_km(rest_lat, rest_lng, user_lat, user_lng)
    # ~2.5 min per km urban delivery speed, minimum 5 min travel time
    travel_minutes = max(5, round(dist_km * 2.5))
    return int(prep_minutes) + travel_minutes
