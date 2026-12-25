
from decimal import Decimal

import pytest

from backend.app.models import Dish, Restaurant, User
from backend.app.services.safety_service import (
    CartLine,
    SafetyError,
    build_safety_policy,
    require_safe_cart,
    validate_cart,
)


def make_user(**overrides):
    values = {
        "diet": "veg",
        "allergens": ["peanut"],
        "default_budget": Decimal("300.00"),
    }

    values.update(overrides)

    return User(**values)


def make_line(
    quantity=1,
    is_open=True,
    **overrides,
):
    values = {
        "id": "T0001",
        "restaurant_id": "T001",
        "name": "Synthetic Test Dish",
        "veg_type": "veg",
        "jain_friendly": True,
        "allergens": [],
        "price": Decimal("180.00"),
    }

    values.update(overrides)

    dish = Dish(**values)

    restaurant = Restaurant(
        id="T001",
        is_open=is_open,
    )

    return CartLine(
        dish=dish,
        restaurant=restaurant,
        quantity=quantity,
    )


def codes(result):
    return {
        violation.code
        for violation in result.violations
    }


@pytest.fixture
def policy():
    return build_safety_policy(make_user())


def test_safe_cart(policy):
    result = validate_cart(
        [make_line()],
        policy,
        Decimal("30.00"),
    )

    assert result.allowed
    assert result.subtotal == Decimal("180.00")
    assert result.total == Decimal("210.00")


def test_diet_cannot_be_weakened():
    policy = build_safety_policy(
        make_user(),
        requested_diet="nonveg",
    )

    assert policy.allowed_types == {"veg"}


def test_requested_diet_narrows_profile():
    policy = build_safety_policy(
        make_user(diet="nonveg"),
        requested_diet="veg",
    )

    assert policy.allowed_types == {"veg"}


def test_allergen_union():
    policy = build_safety_policy(
        make_user(),
        additional_allergens=["dairy"],
    )

    assert policy.excluded_allergens == {
        "peanut", "dairy"
    }


def test_budget_cannot_be_weakened():
    policy = build_safety_policy(
        make_user(),
        requested_budget=Decimal("500.00"),
    )

    assert policy.max_total == Decimal("300.00")


def test_stricter_budget():
    policy = build_safety_policy(
        make_user(),
        requested_budget=Decimal("200.00"),
    )

    assert policy.max_total == Decimal("200.00")


def test_no_budget():
    policy = build_safety_policy(
        make_user(default_budget=None)
    )

    assert policy.max_total is None


@pytest.mark.parametrize(
    "budget",
    [
        Decimal(-1),
        Decimal(0),
        Decimal("NaN"),
    ],
)
def test_invalid_budget(budget):
    with pytest.raises(ValueError):
        build_safety_policy(
            make_user(),
            requested_budget=budget,
        )


@pytest.mark.parametrize(
    "veg_type",
    ["nonveg", "egg"],
)
def test_vegetarian_restrictions(policy, veg_type):
    result = validate_cart(
        [make_line(veg_type=veg_type)],
        policy,
    )

    assert not result.allowed
    assert "DIET_VIOLATION" in codes(result)


def test_jain_restriction():
    policy = build_safety_policy(
        make_user(diet="jain")
    )

    result = validate_cart(
        [make_line(jain_friendly=False)],
        policy,
    )

    assert "JAIN_VIOLATION" in codes(result)


def test_requested_jain_restriction():
    policy = build_safety_policy(
        make_user(),
        requested_diet="jain",
    )

    assert policy.requires_jain


def test_allergen_violation(policy):
    result = validate_cart(
        [make_line(allergens=["peanut"])],
        policy,
    )

    assert not result.allowed
    assert "ALLERGEN_VIOLATION" in codes(result)


def test_closed_restaurant(policy):
    result = validate_cart(
        [make_line(is_open=False)],
        policy,
    )

    assert "RESTAURANT_CLOSED" in codes(result)


def test_catalogue_mismatch(policy):
    result = validate_cart(
        [make_line(restaurant_id="T002")],
        policy,
    )

    assert "CATALOGUE_MISMATCH" in codes(result)


@pytest.mark.parametrize(
    "quantity",
    [0, -1, 100, 1.5, True],
)
def test_invalid_quantity(policy, quantity):
    result = validate_cart(
        [make_line(quantity=quantity)],
        policy,
    )

    assert "INVALID_QUANTITY" in codes(result)


def test_combined_quantity_limit():
    policy = build_safety_policy(
        make_user(default_budget=None)
    )

    result = validate_cart(
        [
            make_line(quantity=60),
            make_line(quantity=40),
        ],
        policy,
    )

    assert "INVALID_QUANTITY" in codes(result)


def test_quantity_exceeds_budget(policy):
    result = validate_cart(
        [make_line(quantity=2)],
        policy,
    )

    assert result.total == Decimal("360.00")
    assert "BUDGET_EXCEEDED" in codes(result)


def test_delivery_fee_exceeds_budget(policy):
    result = validate_cart(
        [make_line(price=Decimal("290.00"))],
        policy,
        Decimal("20.00"),
    )

    assert result.total == Decimal("310.00")
    assert "BUDGET_EXCEEDED" in codes(result)


def test_exact_budget_allowed(policy):
    result = validate_cart(
        [make_line(price=Decimal("270.00"))],
        policy,
        Decimal("30.00"),
    )

    assert result.allowed
    assert result.total == Decimal("300.00")


def test_empty_cart(policy):
    result = validate_cart([], policy)

    assert "EMPTY_CART" in codes(result)


@pytest.mark.parametrize(
    "price",
    [Decimal(-1), Decimal("NaN")],
)
def test_invalid_price(policy, price):
    result = validate_cart(
        [make_line(price=price)],
        policy,
    )

    assert "INVALID_AMOUNT" in codes(result)


@pytest.mark.parametrize(
    "fee",
    [Decimal(-1), Decimal("Infinity")],
)
def test_invalid_delivery_fee(policy, fee):
    result = validate_cart(
        [make_line()],
        policy,
        fee,
    )

    assert "INVALID_AMOUNT" in codes(result)


@pytest.mark.parametrize(
    "price,approvals",
    [
        ("1999.99", 1),
        ("2000.00", 1),
        ("2000.01", 2),
    ],
)
def test_high_value_threshold(price, approvals):
    policy = build_safety_policy(
        make_user(default_budget=None)
    )

    result = validate_cart(
        [make_line(price=Decimal(price))],
        policy,
    )

    assert result.allowed
    assert result.required_approvals == approvals


def test_multiple_violations(policy):
    result = validate_cart(
        [
            make_line(
                veg_type="nonveg",
                allergens=["peanut"],
                is_open=False,
            )
        ],
        policy,
    )

    assert {
        "DIET_VIOLATION",
        "ALLERGEN_VIOLATION",
        "RESTAURANT_CLOSED",
    }.issubset(codes(result))


def test_require_safe_cart_rejects(policy):
    with pytest.raises(SafetyError) as exc:
        require_safe_cart(
            [make_line(allergens=["peanut"])],
            policy,
        )

    assert not exc.value.result.allowed


def test_require_safe_cart_accepts(policy):
    result = require_safe_cart(
        [make_line()],
        policy,
    )

    assert result.allowed
