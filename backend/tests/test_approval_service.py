
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.app.schemas.approval import (
    TrustedApprovalRequest,
)
from backend.app.security.passwords import (
    hash_password,
)
from backend.app.services.approval_service import (
    ApprovalAuthorizationError,
    ApprovalSequenceError,
    record_approval,
    validate_approval_sequence,
    verify_approval_credentials,
)
from backend.app.services.checkout_service import (
    ConfirmationExpiredError,
    ConfirmationStateError,
)

TEST_PASSWORD = "Synthetic-Test-Password-123"


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(TEST_PASSWORD)


@pytest.fixture
def user(password_hash):
    return SimpleNamespace(
        id=uuid4(),
        is_active=True,
        password_hash=password_hash,
    )


@pytest.fixture
def confirmation():
    return SimpleNamespace(
        id=uuid4(),
        status="pending",
        required_approvals=1,
        approval_count=0,
        approved_at=None,
        consumed_at=None,
        expires_at=datetime.now(UTC)
        + timedelta(minutes=10),
    )


@pytest.fixture
def approval_payload():
    return {
        "confirmation_id": str(uuid4()),
        "approved": True,
        "approval_step": 1,
        "password": TEST_PASSWORD,
    }


def test_correct_password_authorized(user):
    verify_approval_credentials(
        user,
        TEST_PASSWORD,
    )


def test_wrong_password_rejected(user):
    with pytest.raises(
        ApprovalAuthorizationError
    ):
        verify_approval_credentials(
            user,
            "Incorrect-password",
        )


def test_inactive_user_rejected(user):
    user.is_active = False

    with pytest.raises(
        ApprovalAuthorizationError
    ):
        verify_approval_credentials(
            user,
            TEST_PASSWORD,
        )


def test_valid_approval_request(
    approval_payload,
):
    request = TrustedApprovalRequest(
        **approval_payload
    )

    assert request.approval_step == 1
    assert request.approved is True


def test_password_masked_in_repr(
    approval_payload,
):
    request = TrustedApprovalRequest(
        **approval_payload
    )

    assert TEST_PASSWORD not in repr(
        request
    )


def test_missing_password_rejected(
    approval_payload,
):
    approval_payload.pop("password")

    with pytest.raises(ValidationError):
        TrustedApprovalRequest(
            **approval_payload
        )


def test_false_approval_rejected(
    approval_payload,
):
    approval_payload["approved"] = False

    with pytest.raises(ValidationError):
        TrustedApprovalRequest(
            **approval_payload
        )


@pytest.mark.parametrize(
    "step",
    [0, 3, -1, True, "1"],
)
def test_invalid_request_step_rejected(
    approval_payload,
    step,
):
    approval_payload["approval_step"] = step

    with pytest.raises(ValidationError):
        TrustedApprovalRequest(
            **approval_payload
        )


@pytest.mark.parametrize(
    "password",
    ["", "short", "x" * 129],
)
def test_invalid_password_length(
    approval_payload,
    password,
):
    approval_payload["password"] = password

    with pytest.raises(ValidationError):
        TrustedApprovalRequest(
            **approval_payload
        )


def test_extra_fields_rejected(
    approval_payload,
):
    approval_payload["is_admin"] = True

    with pytest.raises(ValidationError):
        TrustedApprovalRequest(
            **approval_payload
        )


def test_single_approval_completes(
    confirmation,
):
    record_approval(
        confirmation,
        1,
    )

    assert confirmation.approval_count == 1
    assert confirmation.status == "approved"
    assert confirmation.approved_at is not None


def test_high_value_first_approval_pending(
    confirmation,
):
    confirmation.required_approvals = 2

    record_approval(
        confirmation,
        1,
    )

    assert confirmation.approval_count == 1
    assert confirmation.status == "pending"
    assert confirmation.approved_at is None


def test_high_value_second_approval_completes(
    confirmation,
):
    confirmation.required_approvals = 2

    record_approval(confirmation, 1)
    record_approval(confirmation, 2)

    assert confirmation.approval_count == 2
    assert confirmation.status == "approved"
    assert confirmation.approved_at is not None


def test_duplicate_first_step_rejected(
    confirmation,
):
    confirmation.required_approvals = 2

    record_approval(confirmation, 1)

    with pytest.raises(
        ApprovalSequenceError
    ):
        record_approval(confirmation, 1)

    assert confirmation.approval_count == 1


def test_skipped_first_step_rejected(
    confirmation,
):
    confirmation.required_approvals = 2

    with pytest.raises(
        ApprovalSequenceError
    ):
        record_approval(confirmation, 2)

    assert confirmation.approval_count == 0


def test_second_step_for_low_value_rejected(
    confirmation,
):
    with pytest.raises(
        ApprovalSequenceError
    ):
        record_approval(confirmation, 2)


def test_approved_confirmation_cannot_repeat(
    confirmation,
):
    record_approval(confirmation, 1)

    with pytest.raises(
        ApprovalSequenceError
    ):
        record_approval(confirmation, 1)


def test_expired_confirmation_rejected(
    confirmation,
):
    confirmation.expires_at = (
        datetime.now(UTC)
        - timedelta(seconds=1)
    )

    with pytest.raises(
        ConfirmationExpiredError
    ):
        record_approval(confirmation, 1)


@pytest.mark.parametrize(
    "status",
    ["revoked", "consumed"],
)
def test_unusable_confirmation_rejected(
    confirmation,
    status,
):
    confirmation.status = status

    with pytest.raises(
        ConfirmationStateError
    ):
        record_approval(confirmation, 1)


@pytest.mark.parametrize(
    "step",
    [True, False, "1", 1.0],
)
def test_non_integer_internal_step_rejected(
    confirmation,
    step,
):
    with pytest.raises(
        ApprovalSequenceError
    ):
        validate_approval_sequence(
            confirmation,
            step,
        )


def test_pending_with_all_approvals_rejected(
    confirmation,
):
    confirmation.approval_count = 1

    with pytest.raises(
        ApprovalSequenceError
    ):
        record_approval(confirmation, 1)
