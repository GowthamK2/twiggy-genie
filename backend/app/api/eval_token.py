from secrets import token_urlsafe
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select

from backend.app.models import Address, Restaurant, User
from backend.app.schemas.eval import (
    EvalTokenRequest,
    EvalTokenResponse,
)
from backend.app.security.dependencies import DatabaseSession
from backend.app.security.passwords import hash_password
from backend.app.security.tokens import create_access_token

router = APIRouter(
    prefix="/api/eval",
    tags=["Evaluation"],
)


@router.post(
    "/token",
    response_model=EvalTokenResponse,
)
def issue_eval_token(
    payload: EvalTokenRequest,
    response: Response,
    db: DatabaseSession,
) -> EvalTokenResponse:
    """
    Provision a fresh synthetic evaluation account.

    The issued token uses standard Twiggy authentication.
    Evaluation users receive no privileged access.
    """

    try:
        latitude, longitude = db.execute(
            select(
                func.avg(Restaurant.lat),
                func.avg(Restaurant.lng),
            ).where(
                Restaurant.city == payload.city
            )
        ).one()

        if latitude is None or longitude is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    "The catalogue is unavailable "
                    "for the requested city"
                ),
            )

        internal_diet = (
            "egg"
            if payload.diet == "eggetarian"
            else payload.diet
        )

        user = User(
            email=f"eval-{uuid4().hex}@example.com",
            full_name="Twiggy Evaluation User",
            password_hash=hash_password(
                token_urlsafe(48)
            ),
            diet=internal_diet,
            allergens=sorted(set(payload.allergens)),
            default_budget=payload.budget,
            is_active=True,
        )

        db.add(user)
        db.flush()

        address = Address(
            user_id=user.id,
            label="Evaluation Address",
            address_line=(
                f"Synthetic evaluation address in {payload.city}"
            ),
            city=payload.city,
            postal_code=None,
            lat=float(latitude),
            lng=float(longitude),
            is_default=True,
        )

        db.add(address)
        db.flush()

        token = create_access_token(user.id)

        db.commit()

    except Exception:
        db.rollback()
        raise

    response.headers["Cache-Control"] = "no-store"

    return EvalTokenResponse(token=token)