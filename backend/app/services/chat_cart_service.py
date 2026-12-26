from sqlalchemy.orm import Session

from backend.app.agent.cart_intent import resolve_cart_intent
from backend.app.agent.message_codec import encode_completed_turn
from backend.app.models import User
from backend.app.schemas.cart import CartResponse
from backend.app.schemas.catalogue import DishSearchParams
from backend.app.schemas.conversation import (
    ChatExecutionMetrics,
    ChatRequest,
    ChatResponse,
    ConversationContext,
    ConversationCreate,
)
from backend.app.services.cart_service import (
    CartContextError,
    add_cart_item,
    get_active_cart,
    load_cart_lines,
    lock_user,
    view_cart,
)
from backend.app.services.catalogue_service import (
    CatalogueNotFoundError,
    SearchContextError,
    resolve_address,
)
from backend.app.services.conversation_service import (
    ConversationConflictError,
    append_conversation_messages,
    create_conversation,
    get_owned_conversation,
    require_active_conversation,
    validate_expected_version,
)
from backend.app.services.eta_service import estimate_delivery
from backend.app.services.safety_service import SafetyError


def validate_cart_preferences(
    db: Session,
    user: User,
    context: ConversationContext,
    cart: CartResponse,
    selected_dish_id: str,
) -> None:
    """Revalidate the current cart against conversation preferences."""

    recommendation = next(
        (
            item
            for item in context.recent_recommendations
            if item.dish_id == selected_dish_id
        ),
        None,
    )

    selected = next(
        (
            item
            for item in cart.items
            if item.dish_id == selected_dish_id
        ),
        None,
    )

    if recommendation is None or selected is None:
        raise ConversationConflictError(
            "The selected dish is no longer verified. "
            "Please search again."
        )

    if selected.unit_price != recommendation.price:
        raise ConversationConflictError(
            "The dish price has changed. "
            "Please search again before adding it."
        )

    active_cart = get_active_cart(db, user)

    if active_cart is None:
        raise ConversationConflictError(
            "The active cart could not be verified"
        )

    lines = load_cart_lines(db, active_cart)

    for line in lines:
        if (
            context.city is not None
            and line.restaurant.city != context.city
        ):
            raise ConversationConflictError(
                "A cart item does not match your selected city"
            )

        if line.dish.spice_level < context.min_spice:
            raise ConversationConflictError(
                "A cart item does not meet your spice preference"
            )

    if context.max_eta_minutes is None:
        return

    city = context.city or selected.city

    address = resolve_address(
        db,
        user,
        DishSearchParams(city=city),
    )

    if address is None:
        raise ConversationConflictError(
            "Save a default delivery address before adding "
            "food with a delivery time restriction."
        )

    for line in lines:
        estimate = estimate_delivery(
            line.restaurant.lat,
            line.restaurant.lng,
            address.lat,
            address.lng,
            line.dish.prep_minutes,
        )

        if estimate.eta_minutes > context.max_eta_minutes:
            raise ConversationConflictError(
                "A cart item exceeds your estimated "
                "delivery time restriction."
            )


def render_cart(cart: CartResponse) -> str:
    """Render a response using authoritative cart data."""

    if not cart.items:
        return "Your cart is empty."

    lines = ["Your current cart:"]

    for index, item in enumerate(cart.items, start=1):
        lines.append(
            f"{index}. {item.dish_name} "
            f"({item.dish_id}) x {item.quantity} "
            f"— ₹{item.line_total:.2f}"
        )

    lines.extend(
        [
            "",
            f"Total quantity: {cart.item_count}",
            f"Subtotal: ₹{cart.subtotal:.2f}",
            f"Delivery fee: ₹{cart.delivery_fee:.2f}",
            f"Cart total: ₹{cart.total:.2f}",
        ]
    )

    if not cart.checkout_allowed:
        lines.append(
            "The cart has unresolved safety or "
            "availability restrictions."
        )

    return "\n".join(lines)


def process_cart_turn(
    db: Session,
    user: User,
    access_token: str,
    request: ChatRequest,
    context: ConversationContext,
    expected_version: int,
) -> ChatResponse | None:
    """
    Execute a trusted cart command without calling an LLM.

    The caller owns rollback responsibility.
    Conversation persistence commits the complete transaction.
    """

    intent = resolve_cart_intent(
        request.message,
        context,
        ordinal_order_verified=(
            context.recommendation_order_verified
        ),
    )

    if intent.kind == "not_applicable":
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

            # Resolve again using the locked context.
            intent = resolve_cart_intent(
                request.message,
                context,
                ordinal_order_verified=(
                    context.recommendation_order_verified
                ),
            )

        cart = None
        stop_reason = "completed"

        updated_context = context.model_copy(
            update={
                "recommendation_order_verified": False,
            }
        )

        if intent.kind == "view_cart":
            cart = view_cart(db, locked_user)
            final_response = render_cart(cart)

        elif intent.kind == "add_to_cart":
            if (
                conversation_id is None
                or request.expected_version is None
            ):
                raise ConversationConflictError(
                    "Cart additions require an existing "
                    "conversation and its current version."
                )

            if intent.request is None:
                raise ConversationConflictError(
                    "The cart selection could not be verified"
                )

            cart = add_cart_item(
                db,
                locked_user,
                intent.request,
                commit=False,
            )

            validate_cart_preferences(
                db,
                locked_user,
                context,
                cart,
                intent.request.dish_id,
            )

            selected = next(
                item
                for item in cart.items
                if item.dish_id == intent.request.dish_id
            )

            final_response = (
                f"Added {intent.request.quantity} x "
                f"{selected.dish_name} to your cart.\n\n"
                f"{render_cart(cart)}"
            )

            updated_context = updated_context.model_copy(
                update={
                    "pending_confirmation_id": None,
                }
            )

        elif intent.kind == "clarification_required":
            stop_reason = "clarification_required"

            final_response = intent.message or (
                "Please specify the exact dish ID "
                "and quantity."
            )

        else:
            raise ConversationConflictError(
                "The cart command could not be verified"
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
            cart=cart,
            execution=ChatExecutionMetrics(
                iteration_count=0,
                tool_call_count=0,
                stop_reason=stop_reason,
            ),
        )

    except SafetyError as exc:
        raise ConversationConflictError(
            "The cart addition violates dietary, allergen, "
            "budget, quantity or availability restrictions."
        ) from exc

    except CartContextError as exc:
        raise ConversationConflictError(
            "The cart operation could not be completed. "
            "Please refresh your cart."
        ) from exc

    except (CatalogueNotFoundError, SearchContextError) as exc:
        raise ConversationConflictError(
            "The selected dish or delivery address "
            "could not be verified."
        ) from exc