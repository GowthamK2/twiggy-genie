
import re
from decimal import Decimal

from backend.app.schemas.conversation import (
    ConversationContext,
    ConversationRestrictions,
)
from backend.app.services.safety_service import (
    DIET_RULES,
    SafetyPolicy,
    merge_safety_policies,
)

SUPPORTED_CITIES = (
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Chennai",
    "Pune",
)

ALLERGEN_ALIASES = {
    "peanut": ("peanut",),
    "peanuts": ("peanut",),
    "groundnut": ("peanut",),
    "groundnuts": ("peanut",),
    "dairy": ("dairy",),
    "milk": ("dairy",),
    "gluten": ("gluten",),
    "wheat": ("gluten",),
    "soy": ("soy",),
    "soya": ("soy",),
    "egg": ("egg",),
    "eggs": ("egg",),
    "tree nut": ("tree_nut",),
    "tree nuts": ("tree_nut",),
    "almonds": ("tree_nut",),
    "cashews": ("tree_nut",),
    "nuts": ("peanut", "tree_nut"),
    "shellfish": ("shellfish",),
    "shrimp": ("shellfish",),
    "prawns": ("shellfish",),
    "crab": ("shellfish",),
}

ALIAS_EXPRESSION = "|".join(
    re.escape(alias)
    for alias in sorted(
        ALLERGEN_ALIASES,
        key=len,
        reverse=True,
    )
)

ALLERGEN_TOKEN = (
    rf"\b(?:{ALIAS_EXPRESSION})\b"
)

ALLERGEN_LIST = (
    rf"{ALLERGEN_TOKEN}"
    rf"(?:\s*(?:,\s*(?:(?:and|or)\s+)?"
    rf"|(?:and|or)\s+)"
    rf"{ALLERGEN_TOKEN})*"
)

EXCLUSION_PATTERN = re.compile(
    rf"\b(?:no|without|avoid|exclude|"
    rf"free\s+from)\s+({ALLERGEN_LIST})",
    re.IGNORECASE,
)

ALLERGY_PATTERN = re.compile(
    r"\b(?:allergic\s+to|allergy\s+to)"
    r"\s+([^.!?;\n]+)",
    re.IGNORECASE,
)

ALLERGY_SUFFIX_PATTERN = re.compile(
    rf"({ALLERGEN_TOKEN})"
    rf"\s+allerg(?:y|ies)\b",
    re.IGNORECASE,
)

FREE_SUFFIX_PATTERN = re.compile(
    rf"({ALLERGEN_TOKEN})"
    rf"[-\s]+free\b",
    re.IGNORECASE,
)

AMOUNT = (
    r"(?P<amount>"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)"
    r"(?:\.\d{1,2})?"
    r")(?!\d|[.,]\d)"
)

CURRENCY = r"(?:₹|rs\.?|inr)"

BUDGET_PATTERNS = (
    re.compile(
        rf"\b(?:under|below|within|up\s+to|"
        rf"less\s+than|at\s+most)\s*"
        rf"{CURRENCY}\s*{AMOUNT}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\bbudget\s*(?:of|is|:|=)?\s*"
        rf"(?:{CURRENCY}\s*)?{AMOUNT}",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:under|below|within|up\s+to)"
        rf"\s+{AMOUNT}\s+rupees?\b",
        re.IGNORECASE,
    ),
    re.compile(
        rf"\b(?:under|below|within|up\s+to|"
        rf"less\s+than|at\s+most)\s+{AMOUNT}"
        r"(?=\s*(?:$|[.!?,;]|"
        r"\b(?:that|and|without|with|no|please)\b))",
        re.IGNORECASE,
    ),
)

ETA_PATTERN = re.compile(
    r"\b(?:within|under|in|less\s+than|"
    r"at\s+most)\s+(\d{1,3})"
    r"\s*(?:minutes?|mins?)\b",
    re.IGNORECASE,
)


class PreferenceMemoryError(ValueError):
    """A preference cannot be interpreted safely."""


def extract_city(message: str) -> str | None:
    matches = [
        city
        for city in SUPPORTED_CITIES
        if re.search(
            rf"\b{re.escape(city)}\b",
            message,
            re.IGNORECASE,
        )
    ]

    if len(matches) > 1:
        raise PreferenceMemoryError(
            "Please specify one delivery city"
        )

    return matches[0] if matches else None


def extract_diet(message: str) -> str | None:
    text = message.lower()

    if re.search(
        r"\bjain\b",
        text,
    ):
        return "jain"

    nonveg_pattern = (
        r"\bnon[\s-]?veg(?:etarian)?\b"
    )

    vegetarian_text = re.sub(
        nonveg_pattern,
        "",
        text,
    )

    if re.search(
        r"\bveg(?:etarian)?\b",
        vegetarian_text,
    ):
        return "veg"

    if re.search(
        r"\b(?:eggetarian|eggitarian)\b",
        text,
    ):
        return "egg"

    if re.search(
        nonveg_pattern,
        text,
    ):
        return "nonveg"

    return None


def allergens_from_fragment(
    fragment: str,
) -> set[str]:
    allergens: set[str] = set()

    for match in re.finditer(
        ALLERGEN_TOKEN,
        fragment,
        re.IGNORECASE,
    ):
        allergens.update(
            ALLERGEN_ALIASES[
                match.group().lower()
            ]
        )

    return allergens


def extract_allergens(
    message: str,
) -> list[str]:
    allergens: set[str] = set()

    for pattern in (
        EXCLUSION_PATTERN,
        ALLERGY_SUFFIX_PATTERN,
        FREE_SUFFIX_PATTERN,
    ):
        for match in pattern.finditer(message):
            allergens.update(
                allergens_from_fragment(
                    match.group(1)
                )
            )

    for match in ALLERGY_PATTERN.finditer(
        message
    ):
        fragment = match.group(1).strip()

        if not re.fullmatch(
            ALLERGEN_LIST,
            fragment,
            re.IGNORECASE,
        ):
            raise PreferenceMemoryError(
                "Please clarify your allergen "
                "exclusions using supported "
                "catalogue allergens"
            )

        allergens.update(
            allergens_from_fragment(fragment)
        )

    return sorted(allergens)


def extract_budget(
    message: str,
) -> Decimal | None:
    budgets = [
        Decimal(
            match.group("amount").replace(",", "")
        )
        for pattern in BUDGET_PATTERNS
        for match in pattern.finditer(message)
    ]

    if any(budget <= 0 for budget in budgets):
        raise PreferenceMemoryError(
            "Budget must be positive"
        )

    return min(budgets) if budgets else None


def extract_min_spice(
    message: str,
) -> int:
    if re.search(
        r"\b(?:not|less|non)[\s-]+spicy\b",
        message,
        re.IGNORECASE,
    ):
        return 0

    if re.search(
        r"\b(?:very|extra)\s+spicy\b",
        message,
        re.IGNORECASE,
    ):
        return 4

    if re.search(
        r"\bspicy\b",
        message,
        re.IGNORECASE,
    ):
        return 3

    return 0


def extract_max_eta(
    message: str,
) -> int | None:
    estimates = [
        int(match.group(1))
        for match in ETA_PATTERN.finditer(
            message
        )
    ]

    return min(estimates) if estimates else None



def is_hinglish(message: str) -> bool:
    return bool(re.search(
        r"\b(?:mujhe|chahiye|dikhao|batao|khana|khaana|"
        r"bina|nahi|nahin|mat|teekha|tikha|shakahari|"
        r"maansahari|rupaye|moongfali|mungfali|"
        r"ke\s+andar|se\s+kam|se\s+allergy|allergy\s+hai)\b",
        message,
        re.IGNORECASE,
    ))


def normalize_hinglish_preferences(message: str) -> str:
    """Normalize supported Roman Hindi phrases for safety parsing."""

    if re.search(r"[\u0900-\u097f]", message):
        raise PreferenceMemoryError(
            "Please restate the request in English or Roman Hindi "
            "so all safety restrictions can be verified"
        )

    if not is_hinglish(message):
        return message

    if re.search(
        r"\b(?:non[\s-]?veg(?:etarian)?|veg(?:etarian)?|"
        r"shakahari|shaakahari|maansahari)\s+"
        r"(?:(?:khana|khaana|food)\s+)?"
        r"(?:nahi|nahin|mat)\b",
        message,
        re.IGNORECASE,
    ):
        raise PreferenceMemoryError(
            "Please clarify your dietary restriction"
        )

    text = message

    aliases = {
        "moongfali": "peanut",
        "mungfali": "peanut",
        "doodh": "milk",
        "anda": "egg",
        "ande": "eggs",
        "badam": "almonds",
        "badaam": "almonds",
        "kaju": "cashews",
        "gehun": "wheat",
        "gehu": "wheat",
        "jhinga": "shrimp",
        "aur": "and",
    }

    for hindi, english in aliases.items():
        text = re.sub(
            rf"\b{hindi}\b",
            english,
            text,
            flags=re.IGNORECASE,
        )

    text = re.sub(
        rf"({ALLERGEN_LIST})\s+se\s+allergy\s+hai\b",
        r"allergy to \1.",
        text,
        flags=re.IGNORECASE,
    )

    def normalize_without(match: re.Match[str]) -> str:
        if re.match(
            r"\s*(?:and|or)\s+",
            text[match.end():],
            re.IGNORECASE,
        ):
            raise PreferenceMemoryError(
                "Please clarify all requested allergen exclusions"
            )

        return f"without {match.group(1)}"

    text = re.sub(
        rf"\bbina\s+({ALLERGEN_LIST})",
        normalize_without,
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        rf"({ALLERGEN_LIST})\s+"
        r"(?:nahi|nahin|mat\s+dalna|mat\s+daalna)"
        r"(?:\s+chahiye)?\b",
        r"without \1",
        text,
        flags=re.IGNORECASE,
    )

    if re.search(
        r"\b(?:bina|se\s+allerg(?:y|ic)|allergy\s+hai)\b",
        text,
        re.IGNORECASE,
    ):
        raise PreferenceMemoryError(
            "Please clarify your allergen exclusions using "
            "supported catalogue allergens"
        )

    text = re.sub(
        r"\b(?:shakahari|shaakahari)\b",
        "vegetarian",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        r"\bmaansahari\b",
        "nonveg",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        r"\b(\d{1,3})\s*(?:minutes?|mins?)\s+"
        r"(?:ke\s+andar|se\s+kam)\b",
        r"within \1 minutes",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        r"(?:rs\.?|inr|\u20b9)?\s*"
        r"(\d+(?:,\d{3})*(?:\.\d{1,2})?)\s*"
        r"(?:rupaye|rupay|rupees?|rs\.?)?\s+"
        r"(?:ke\s+andar|se\s+kam)\b",
        r" budget \1",
        text,
        flags=re.IGNORECASE,
    )

    for pattern, replacement in (
        (r"\b(?:bahut|zyada)\s+(?:teekha|tikha)\b", "very spicy"),
        (r"\bkam\s+(?:teekha|tikha)\b", "less spicy"),
        (r"\b(?:teekha|tikha)\s+(?:nahi|nahin)\b", "not spicy"),
        (r"\b(?:teekha|tikha)\b", "spicy"),
    ):
        text = re.sub(
            pattern, replacement, text, flags=re.IGNORECASE
        )

    return text


def parse_explicit_preferences(
    message: str,
) -> ConversationContext:
    """Extract common explicitly stated preferences."""

    message = normalize_hinglish_preferences(message)

    return ConversationContext(
        city=extract_city(message),
        restrictions=ConversationRestrictions(
            diet=extract_diet(message),
            exclude_allergens=extract_allergens(
                message
            ),
            max_total=extract_budget(message),
        ),
        min_spice=extract_min_spice(message),
        max_eta_minutes=extract_max_eta(message),
    )


def restrictions_to_policy(
    restrictions: ConversationRestrictions,
) -> SafetyPolicy:
    """Represent conversation constraints as a safety policy."""

    return SafetyPolicy(
        allowed_types=DIET_RULES[
            restrictions.diet or "nonveg"
        ],
        requires_jain=(
            restrictions.diet == "jain"
        ),
        excluded_allergens=frozenset(
            restrictions.exclude_allergens
        ),
        max_total=restrictions.max_total,
    )


def merge_restrictions(
    previous: ConversationRestrictions,
    requested: ConversationRestrictions,
) -> ConversationRestrictions:
    """Reuse the existing restrictive safety merge."""

    policy = merge_safety_policies(
        restrictions_to_policy(previous),
        restrictions_to_policy(requested),
    )

    diet = None

    if policy.requires_jain:
        diet = "jain"

    elif (
        previous.diet is not None
        or requested.diet is not None
    ):
        diet = next(
            name
            for name in (
                "veg",
                "egg",
                "nonveg",
            )
            if DIET_RULES[name]
            == policy.allowed_types
        )

    return ConversationRestrictions(
        diet=diet,
        exclude_allergens=sorted(
            policy.excluded_allergens
        ),
        max_total=policy.max_total,
    )


def merge_eta_limits(
    previous: int | None,
    requested: int | None,
) -> int | None:
    values = [
        value
        for value in (
            previous,
            requested,
        )
        if value is not None
    ]

    return min(values) if values else None


def apply_user_preferences(
    context: ConversationContext,
    message: str,
) -> ConversationContext:
    """Update conversation memory without weakening safety."""

    if context.needs_clarification:
        raise PreferenceMemoryError(
            "This conversation has unresolved preferences. "
            "Start a new conversation with your complete request"
        )

    requested = parse_explicit_preferences(
        message
    )

    city = requested.city or context.city

    restrictions = merge_restrictions(
        context.restrictions,
        requested.restrictions,
    )

    min_spice = max(
        context.min_spice,
        requested.min_spice,
    )

    max_eta = merge_eta_limits(
        context.max_eta_minutes,
        requested.max_eta_minutes,
    )

    changed = (
        city != context.city
        or restrictions != context.restrictions
        or min_spice != context.min_spice
        or max_eta != context.max_eta_minutes
    )

    return ConversationContext(
        city=city,
        restrictions=restrictions,
        min_spice=min_spice,
        max_eta_minutes=max_eta,
        recent_recommendations=(
            []
            if changed
            else context.recent_recommendations
        ),
        pending_confirmation_id=(
            None
            if changed
            else context.pending_confirmation_id
        ),
        recommendation_order_verified=(
            False
            if changed
            else context.recommendation_order_verified
        ),
    )
