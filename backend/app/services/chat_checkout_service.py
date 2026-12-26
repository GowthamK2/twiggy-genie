from sqlalchemy.orm import Session

from backend.app.agent.checkout_intent import (
    resolve_checkout_intent,
)
from backend.app.agent.message_codec import encode_completed_turn
from backend.app.models import User
from backend.app.schemas.cart import CartRestrictions
from backend.app.schemas.checkout import (
    CheckoutPreviewRequest,
    CheckoutPreviewResponse,
)
from backend.app.schemas.confirmed_order import (
    ConfirmedOrderRequest,
)
from backend.app.schemas.conversation import (
    ChatExecutionMetrics,
    ChatRequest,
    ChatResponse,
    ConversationContext,
    ConversationCreate,
)
from backend.app.services.cart_service import (
    CartContextError,
    get_active_cart,
    load_cart_lines,
    lock_user,
    validate_proposed_cart,
    view_cart,
)
from backend.app.services.checkout_service import (
    ConfirmationNotFoundError,
    ConfirmationStateError,
    build_confirmation_response,
    get_owned_confirmation,
    preview_order,
)
from backend.app.services.checkout_snapshot import (
    CheckoutContextError,
    CheckoutNotFoundError,
    CheckoutSnapshot,
)
from backend.app.services.confirmed_order_service import (
    submit_confirmed_order,
)
from backend.app.services.conversation_service import (
    ConversationConflictError,
    append_conversation_messages,
    create_conversation,
    get_owned_conversation,
    require_active_conversation,
    validate_expected_version,
)
from backend.app.services.order_service import OrderConflictError
from backend.app.services.safety_service import SafetyError


def validate_checkout_context(
    db: Session,
    user: User,
    context: ConversationContext,
    snapshot: CheckoutSnapshot,
) -> None:
    """Enforce conversation restrictions on a locked snapshot."""

    if context.needs_clarification:
        raise ConversationConflictError(
            "Unresolved safety preferences prevent checkout"
        )

    cart = get_active_cart(db, user)

    if cart is None or cart.id != snapshot.cart_id:
        raise ConversationConflictError(
            "The checkout cart could not be verified"
        )

    lines = load_cart_lines(
        db,
        cart,
    )

    restrictions = CartRestrictions(
        diet=context.restrictions.diet,
        exclude_allergens=(
            context.restrictions.exclude_allergens
        ),
        max_total=context.restrictions.max_total,
    )

    validate_proposed_cart(
        user,
        lines,
        restrictions,
        cart=cart,
    )

    if (
        context.city is not None
        and snapshot.delivery_address.city != context.city
    ):
        raise ConversationConflictError(
            "The delivery address does not match "
            "your selected city"
        )

    for line in lines:
        if line.dish.spice_level < context.min_spice:
            raise ConversationConflictError(
                "A cart item does not meet "
                "your spice preference"
            )

    if (
        context.max_eta_minutes is not None
        and snapshot.eta_minutes > context.max_eta_minutes
    ):
        raise ConversationConflictError(
            "The estimated checkout delivery time "
            "exceeds your requested limit"
        )


def render_checkout_preview(
    preview: CheckoutPreviewResponse,
) -> str:
    """Render verified checkout information."""

    lines = ["Please review your order:"]

    for index, item in enumerate(
        preview.cart.items,
        start=1,
    ):
        lines.append(
            f"{index}. {item.dish_name} "
            f"x {item.quantity} "
            f"— ₹{item.line_total:.2f}"
        )

    lines.extend(
        [
            "",
            f"Subtotal: ₹{preview.subtotal:.2f}",
            f"Delivery fee: ₹{preview.delivery_fee:.2f}",
            f"Order total: ₹{preview.total_amount:.2f}",
            f"Delivery city: {preview.delivery_address.city}",
            (
                "Estimated delivery time: "
                f"{preview.eta_minutes} minutes"
            ),
            (
                "Required explicit approvals: "
                f"{preview.required_approvals}"
            ),
            "",
            preview.message,
            "",
            (
                "Reply yes to approve this exact order. "
                "Do not enter your password in chat."
            ),
            "No order has been placed.",
        ]
    )

    return "\n".join(lines)


def process_checkout_turn(
    db: Session,
    user: User,
    access_token: str,
    request: ChatRequest,
    context: ConversationContext,
    expected_version: int,
) -> ChatResponse | None:
    """Handle trusted checkout commands without LLM inference."""

    intent = resolve_checkout_intent(
        request.message,
        has_pending_confirmation=(
            context.pending_confirmation_id is not None
        ),
    )

    if intent == "not_applicable":
        return None

    try:
        locked_user = lock_user(db, user)

        conversation_id = request.conversation_id

        if conversation_id is not None:
            conversation = get_owned_conversation(
                db,
                locked_user,
                conversation_id,
                lock=True,
            )

            require_active_conversation(conversation)

            validate_expected_version(
                conversation,
                expected_version,
            )

            if request.expected_version is not None:
                validate_expected_version(
                    conversation,
                    request.expected_version,
                )

            context = ConversationContext.model_validate(
                conversation.context
            )

            intent = resolve_checkout_intent(
                request.message,
                has_pending_confirmation=(
                    context.pending_confirmation_id
                    is not None
                ),
            )

        preview = None
        confirmation_status = None
        order = None
        cart = None
        stop_reason = "completed"

        updated_context = context.model_copy(
            update={
                "recommendation_order_verified": False,
            }
        )

        if intent in ("preview_order", "place_order"):
            if (
                conversation_id is None
                or request.expected_version is None
            ):
                raise ConversationConflictError(
                    "Checkout preview requires an existing "
                    "conversation and its current version."
                )

            preview = preview_order(
                db,
                locked_user,
                CheckoutPreviewRequest(),
                commit=False,
                snapshot_validator=lambda snapshot: (
                    validate_checkout_context(
                        db,
                        locked_user,
                        context,
                        snapshot,
                    )
                ),
            )

            updated_context = updated_context.model_copy(
                update={
                    "pending_confirmation_id": (
                        preview.confirmation_id
                    ),
                    "pending_confirmation_version": expected_version + 1,
                    "pending_approval_step": 1,
                }
            )

            final_response = render_checkout_preview(
                preview
            )

        elif intent == "approval_status":
            if context.pending_confirmation_id is None:
                stop_reason = "clarification_required"

                final_response = (
                    "Create an order preview first. "
                    "Review the preview before confirming."
                )

            else:
                confirmation = get_owned_confirmation(
                    db,
                    locked_user,
                    context.pending_confirmation_id,
                    lock=True,
                )

                confirmation_status = (
                    build_confirmation_response(
                        confirmation
                    )
                )

                final_response = (
                    f"{confirmation_status.message}\n"
                    "No approval was recorded by this message. "
                    "Type checkout to review the order again."
                )

        elif intent == "confirm_order":
            if (
                conversation_id is None
                or request.expected_version is None
                or context.pending_confirmation_id is None
                or context.pending_confirmation_version
                != expected_version
            ):
                raise ConversationConflictError(
                    "Checkout confirmation is no longer current. "
                    "Review a new checkout preview."
                )

            result = submit_confirmed_order(
                db,
                locked_user,
                ConfirmedOrderRequest(
                    confirmation_id=context.pending_confirmation_id,
                    approval_step=context.pending_approval_step,
                ),
                commit=False,
                snapshot_validator=lambda snapshot: (
                    validate_checkout_context(
                        db,
                        locked_user,
                        context,
                        snapshot,
                    )
                ),
            )

            confirmation_status = result.confirmation
            order = result.order
            cart = view_cart(db, locked_user)

            if result.user_action_required:
                updated_context = updated_context.model_copy(
                    update={
                        "pending_confirmation_version": expected_version + 1,
                        "pending_approval_step": 2,
                    }
                )

                final_response = (
                    "First approval recorded. "
                    "Your order exceeds Rs.2000. "
                    "Reply yes again to confirm the final purchase. "
                    "No order has been placed yet."
                )

            else:
                if order is None:
                    raise ConversationConflictError(
                        "Order placement could not be verified"
                    )

                updated_context = updated_context.model_copy(
                    update={
                        "pending_confirmation_id": None,
                        "pending_confirmation_version": None,
                        "pending_approval_step": 1,
                    }
                )

                final_response = (
                    f"Order placed successfully!\n"
                    f"Order ID: {order.id}\n"
                    f"Total: Rs.{order.total_amount:.2f}\n"
                    f"Estimated delivery: {order.eta_minutes} minutes."
                )

        else:
            raise ConversationConflictError(
                "The checkout command could not be verified"
            )

        records = encode_completed_turn(
            request.message,
            final_response,
            secrets=(access_token,),
        )

        public_response = records[1].payload[
            "data"
        ]["content"]

        if conversation_id is None:
            created = create_conversation(
                db,
                locked_user,
                ConversationCreate(),
                commit=False,
            )

            conversation_id = created.id
            expected_version = created.version

        saved = append_conversation_messages(
            db,
            locked_user,
            conversation_id,
            expected_version=expected_version,
            messages=records,
            context=updated_context,
        )

        return ChatResponse(
            conversation=saved,
            response=public_response,
            recommendations=[],
            cart=preview.cart if preview else cart,
            order=order,
            checkout_preview=preview,
            checkout_confirmation=confirmation_status,
            execution=ChatExecutionMetrics(
                iteration_count=0,
                tool_call_count=0,
                stop_reason=stop_reason,
            ),
        )

    except (
        ConfirmationStateError,
        OrderConflictError,
    ) as exc:
        raise ConversationConflictError(
            str(exc)
        ) from exc

    except SafetyError as exc:
        raise ConversationConflictError(
            "Checkout violates your dietary, allergen, "
            "budget or availability restrictions."
        ) from exc

    except CheckoutContextError as exc:
        raise ConversationConflictError(
            str(exc)
        ) from exc

    except (
        CartContextError,
        CheckoutNotFoundError,
        ConfirmationNotFoundError,
    ) as exc:
        raise ConversationConflictError(
            "The checkout cart, address or confirmation "
            "could not be verified."
        ) from exc