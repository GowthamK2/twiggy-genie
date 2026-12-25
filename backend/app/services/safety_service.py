
from dataclasses import dataclass
from decimal import Decimal

from backend.app.models import Dish, Restaurant, User

DIET_RULES = {
    "veg": frozenset({"veg"}),
    "egg": frozenset({"veg", "egg"}),
    "nonveg": frozenset({"veg", "egg", "nonveg"}),
    "jain": frozenset({"veg"}),
}

MIN_QUANTITY = 1
MAX_QUANTITY = 99

HIGH_VALUE_THRESHOLD = Decimal("2000.00")


@dataclass(frozen=True)
class SafetyViolation:
    code: str
    message: str
    dish_id: str | None = None


@dataclass(frozen=True)
class SafetyPolicy:
    allowed_types: frozenset[str]
    requires_jain: bool
    excluded_allergens: frozenset[str]
    max_total: Decimal | None


@dataclass(frozen=True)
class CartLine:
    dish: Dish
    restaurant: Restaurant
    quantity: int


@dataclass(frozen=True)
class SafetyResult:
    violations: tuple[SafetyViolation, ...]
    subtotal: Decimal
    delivery_fee: Decimal
    total: Decimal

    @property
    def allowed(self) -> bool:
        return not self.violations

    @property
    def required_approvals(self) -> int:
        return (
            2
            if self.total > HIGH_VALUE_THRESHOLD
            else 1
        )


class SafetyError(ValueError):
    def __init__(self, result: SafetyResult):
        self.result = result

        super().__init__(
            "; ".join(
                violation.message
                for violation in result.violations
            )
        )


def build_safety_policy(
    user: User,
    requested_diet: str | None = None,
    additional_allergens: list[str] | None = None,
    requested_budget: Decimal | None = None,
) -> SafetyPolicy:
    allowed_types = DIET_RULES[user.diet]

    if requested_diet is not None:
        allowed_types = (
            allowed_types
            & DIET_RULES[requested_diet]
        )

    allergens = (
        frozenset(user.allergens)
        | frozenset(additional_allergens or [])
    )

    budgets = [
        budget
        for budget in (
            user.default_budget,
            requested_budget,
        )
        if budget is not None
    ]

    for budget in budgets:
        if not budget.is_finite() or budget <= 0:
            raise ValueError("Invalid budget")

    return SafetyPolicy(
        allowed_types=allowed_types,
        requires_jain=(
            user.diet == "jain"
            or requested_diet == "jain"
        ),
        excluded_allergens=allergens,
        max_total=min(budgets) if budgets else None,
    )


def merge_safety_policies(
    first: SafetyPolicy,
    second: SafetyPolicy,
) -> SafetyPolicy:
    allowed_types = (
        first.allowed_types
        & second.allowed_types
    )

    requires_jain = (
        first.requires_jain
        or second.requires_jain
    )

    if requires_jain:
        allowed_types &= frozenset({"veg"})

    if not allowed_types:
        raise ValueError(
            "Conflicting dietary restrictions"
        )

    excluded_allergens = (
        first.excluded_allergens
        | second.excluded_allergens
    )

    budgets = [
        budget
        for budget in (
            first.max_total,
            second.max_total,
        )
        if budget is not None
    ]

    for budget in budgets:
        if not budget.is_finite() or budget <= 0:
            raise ValueError("Invalid budget")

    return SafetyPolicy(
        allowed_types=allowed_types,
        requires_jain=requires_jain,
        excluded_allergens=excluded_allergens,
        max_total=min(budgets) if budgets else None,
    )


def validate_line(
    line: CartLine,
    policy: SafetyPolicy,
) -> list[SafetyViolation]:
    dish = line.dish
    restaurant = line.restaurant

    violations = []

    if dish.restaurant_id != restaurant.id:
        violations.append(
            SafetyViolation(
                code="CATALOGUE_MISMATCH",
                message=(
                    "Dish does not belong "
                    "to this restaurant"
                ),
                dish_id=dish.id,
            )
        )

    if not restaurant.is_open:
        violations.append(
            SafetyViolation(
                code="RESTAURANT_CLOSED",
                message="Restaurant is closed",
                dish_id=dish.id,
            )
        )

    if dish.veg_type not in policy.allowed_types:
        violations.append(
            SafetyViolation(
                code="DIET_VIOLATION",
                message=(
                    "Dish violates dietary restrictions"
                ),
                dish_id=dish.id,
            )
        )

    if policy.requires_jain and not (
        dish.veg_type == "veg"
        and dish.jain_friendly
    ):
        violations.append(
            SafetyViolation(
                code="JAIN_VIOLATION",
                message="Dish is not Jain friendly",
                dish_id=dish.id,
            )
        )

    matched_allergens = (
        set(dish.allergens)
        & policy.excluded_allergens
    )

    if matched_allergens:
        names = ", ".join(
            sorted(matched_allergens)
        )

        violations.append(
            SafetyViolation(
                code="ALLERGEN_VIOLATION",
                message=(
                    f"Dish contains excluded allergens: {names}"
                ),
                dish_id=dish.id,
            )
        )

    if (
        type(line.quantity) is not int
        or not MIN_QUANTITY
        <= line.quantity
        <= MAX_QUANTITY
    ):
        violations.append(
            SafetyViolation(
                code="INVALID_QUANTITY",
                message=(
                    "Quantity must be an integer "
                    "from 1 to 99"
                ),
                dish_id=dish.id,
            )
        )

    if not dish.price.is_finite() or dish.price < 0:
        violations.append(
            SafetyViolation(
                code="INVALID_AMOUNT",
                message="Invalid dish price",
                dish_id=dish.id,
            )
        )

    return violations


def validate_cart(
    lines: list[CartLine],
    policy: SafetyPolicy,
    delivery_fee: Decimal = Decimal("0.00"),
) -> SafetyResult:
    violations = []
    subtotal = Decimal("0.00")

    if not lines:
        violations.append(
            SafetyViolation(
                code="EMPTY_CART",
                message="Cart must contain at least one dish",
            )
        )

    quantities: dict[str, int] = {}

    for line in lines:
        line_violations = validate_line(
            line,
            policy,
        )

        violations.extend(line_violations)

        if (
            type(line.quantity) is int
            and line.quantity > 0
        ):
            quantities[line.dish.id] = (
                quantities.get(line.dish.id, 0)
                + line.quantity
            )

        invalid_amount = any(
            violation.code
            in {
                "INVALID_QUANTITY",
                "INVALID_AMOUNT",
            }
            for violation in line_violations
        )

        if not invalid_amount:
            subtotal += (
                line.dish.price * line.quantity
            )

    for dish_id, quantity in quantities.items():
        if quantity > MAX_QUANTITY:
            violations.append(
                SafetyViolation(
                    code="INVALID_QUANTITY",
                    message=(
                        "Combined dish quantity exceeds 99"
                    ),
                    dish_id=dish_id,
                )
            )

    if (
        not delivery_fee.is_finite()
        or delivery_fee < 0
    ):
        violations.append(
            SafetyViolation(
                code="INVALID_AMOUNT",
                message="Invalid delivery fee",
            )
        )

        delivery_fee = Decimal("0.00")

    total = subtotal + delivery_fee

    if (
        policy.max_total is not None
        and total > policy.max_total
    ):
        violations.append(
            SafetyViolation(
                code="BUDGET_EXCEEDED",
                message=(
                    "Cart total exceeds "
                    "the permitted budget"
                ),
            )
        )

    return SafetyResult(
        violations=tuple(violations),
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=total,
    )


def require_safe_cart(
    lines: list[CartLine],
    policy: SafetyPolicy,
    delivery_fee: Decimal = Decimal("0.00"),
) -> SafetyResult:
    result = validate_cart(
        lines,
        policy,
        delivery_fee,
    )

    if not result.allowed:
        raise SafetyError(result)

    return result
