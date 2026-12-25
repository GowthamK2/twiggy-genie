
from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend.app.services.checkout_snapshot import (
    CheckoutContextError,
    calculate_checkout_eta,
    calculate_snapshot_hash,
    canonical_json,
    money_string,
    validate_delivery_city,
)


@pytest.fixture
def payload():
    return {
        "snapshot_version": 1,
        "user_id": "test-user",
        "cart_id": "test-cart",
        "cart_version": 2,
        "items": [
            {
                "dish_id": "TEST1",
                "quantity": 1,
                "unit_price": "250.00",
            }
        ],
        "delivery_address": {
            "city": "Chennai",
            "address_line": "Test address",
        },
        "policy": {
            "allowed_veg_types": ["veg"],
            "excluded_allergens": ["peanut"],
            "max_total": "300.00",
        },
        "amounts": {
            "total_amount": "250.00",
        },
        "required_approvals": 1,
    }


def test_hash_is_deterministic(payload):
    first = calculate_snapshot_hash(
        payload
    )

    second = calculate_snapshot_hash(
        deepcopy(payload)
    )

    assert first == second
    assert len(first) == 64


def test_dictionary_order_does_not_change_hash(
    payload,
):
    reversed_payload = dict(
        reversed(list(payload.items()))
    )

    assert calculate_snapshot_hash(
        payload
    ) == calculate_snapshot_hash(
        reversed_payload
    )


def test_canonical_json():
    assert canonical_json(
        {"b": 2, "a": 1}
    ) == '{"a":1,"b":2}'


def test_quantity_change_invalidates_hash(
    payload,
):
    changed = deepcopy(payload)
    changed["items"][0]["quantity"] = 2

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


def test_price_change_invalidates_hash(
    payload,
):
    changed = deepcopy(payload)
    changed["items"][0]["unit_price"] = (
        "300.00"
    )

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


def test_address_change_invalidates_hash(
    payload,
):
    changed = deepcopy(payload)

    changed["delivery_address"][
        "address_line"
    ] = "Different address"

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


def test_user_change_invalidates_hash(
    payload,
):
    changed = deepcopy(payload)
    changed["user_id"] = "another-user"

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


def test_cart_change_invalidates_hash(
    payload,
):
    changed = deepcopy(payload)
    changed["cart_id"] = "another-cart"

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


def test_version_change_invalidates_hash(
    payload,
):
    changed = deepcopy(payload)
    changed["cart_version"] = 3

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


def test_budget_change_invalidates_hash(
    payload,
):
    changed = deepcopy(payload)

    changed["policy"]["max_total"] = (
        "200.00"
    )

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


def test_allergen_change_invalidates_hash(
    payload,
):
    changed = deepcopy(payload)

    changed["policy"][
        "excluded_allergens"
    ].append("dairy")

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


def test_approval_requirement_changes_hash(
    payload,
):
    changed = deepcopy(payload)
    changed["required_approvals"] = 2

    assert calculate_snapshot_hash(
        payload
    ) != calculate_snapshot_hash(
        changed
    )


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("250", "250.00"),
        ("250.0", "250.00"),
        ("250.50", "250.50"),
        ("0", "0.00"),
    ],
)
def test_money_normalization(
    amount,
    expected,
):
    assert money_string(
        Decimal(amount)
    ) == expected


@pytest.mark.parametrize(
    "amount",
    [
        "-1",
        "NaN",
        "Infinity",
        "-Infinity",
    ],
)
def test_invalid_money_rejected(amount):
    with pytest.raises(
        CheckoutContextError
    ):
        money_string(
            Decimal(amount)
        )


def test_nonfinite_json_rejected():
    with pytest.raises(ValueError):
        canonical_json(
            {"value": float("nan")}
        )


def make_line(
    city="Chennai",
    prep_minutes=10,
):
    return SimpleNamespace(
        restaurant=SimpleNamespace(
            city=city,
            lat=13.0827,
            lng=80.2707,
        ),
        dish=SimpleNamespace(
            prep_minutes=prep_minutes,
        ),
        quantity=1,
    )


@pytest.fixture
def address():
    return SimpleNamespace(
        city="Chennai",
        lat=13.0827,
        lng=80.2707,
    )


def test_matching_delivery_city(address):
    validate_delivery_city(
        [make_line()],
        address,
    )


def test_delivery_city_mismatch(address):
    with pytest.raises(
        CheckoutContextError
    ):
        validate_delivery_city(
            [make_line(city="Mumbai")],
            address,
        )


def test_empty_cart_rejected(address):
    with pytest.raises(
        CheckoutContextError
    ):
        validate_delivery_city(
            [],
            address,
        )


def test_single_dish_eta(address):
    eta = calculate_checkout_eta(
        [make_line(prep_minutes=10)],
        address,
    )

    assert eta == 15


def test_multiple_dish_eta(address):
    eta = calculate_checkout_eta(
        [
            make_line(prep_minutes=10),
            make_line(prep_minutes=25),
        ],
        address,
    )

    assert eta == 30


def test_empty_eta_rejected(address):
    with pytest.raises(
        CheckoutContextError
    ):
        calculate_checkout_eta(
            [],
            address,
        )
