
from decimal import Decimal

from sqlalchemy import CheckConstraint, Numeric, Uuid
from sqlalchemy.orm import configure_mappers

from backend.app.db.base import Base
from backend.app.models import Address, User


def test_user_tables_registered():
    assert "users" in Base.metadata.tables
    assert "addresses" in Base.metadata.tables


def test_user_uuid_primary_key():
    column = User.__table__.c.id

    assert column.primary_key
    assert isinstance(column.type, Uuid)
    assert column.default is not None


def test_address_uuid_primary_key():
    column = Address.__table__.c.id

    assert column.primary_key
    assert isinstance(column.type, Uuid)


def test_user_email_unique():
    assert User.__table__.c.email.unique is True


def test_password_hash_required():
    columns = User.__table__.c

    assert "password_hash" in columns
    assert "password" not in columns
    assert columns.password_hash.nullable is False


def test_user_budget_numeric():
    column = User.__table__.c.default_budget

    assert isinstance(column.type, Numeric)
    assert column.nullable is True
    assert column.type.scale == 2


def test_user_diet_constraint():
    constraints = {
        constraint.name
        for constraint in User.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert "ck_users_diet" in constraints
    assert "ck_users_default_budget" in constraints
    assert "ck_users_email_normalized" in constraints


def test_user_address_foreign_key():
    foreign_key = next(
        iter(Address.__table__.c.user_id.foreign_keys)
    )

    assert foreign_key.target_fullname == "users.id"
    assert foreign_key.ondelete == "CASCADE"


def test_user_address_relationship():
    configure_mappers()

    user = User(
        email="test@example.com",
        full_name="Test User",
        password_hash="test-placeholder",
        diet="veg",
        allergens=["peanut"],
    )

    address = Address(
        label="Home",
        city="Chennai",
    )

    user.addresses.append(address)

    assert address.user is user
    assert address in user.addresses


def test_default_address_unique_index():
    index = next(
        index
        for index in Address.__table__.indexes
        if index.name == "uq_addresses_user_default"
    )

    assert index.unique is True
    assert list(index.columns.keys()) == ["user_id"]

    predicate = index.dialect_options["postgresql"]["where"]

    assert str(predicate) == "is_default IS TRUE"


def test_user_preferences_mapping():
    user = User(
        email="test@example.com",
        full_name="Test User",
        password_hash="test-placeholder",
        diet="jain",
        allergens=["peanut", "dairy"],
        default_budget=Decimal("300.00"),
    )

    assert user.diet == "jain"
    assert user.allergens == ["peanut", "dairy"]
    assert user.default_budget == Decimal("300.00")


def test_address_coordinate_mapping():
    address = Address(
        label="Home",
        address_line="Example test address",
        city="Chennai",
        lat=13.0827,
        lng=80.2707,
        is_default=True,
    )

    assert address.city == "Chennai"
    assert address.lat == 13.0827
    assert address.lng == 80.2707
    assert address.is_default is True
