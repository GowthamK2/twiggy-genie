
import re
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.agent.graph import run_agent
from backend.app.agent.history import load_agent_history
from backend.app.agent.input_state import build_initial_state
from backend.app.agent.message_codec import encode_completed_turn
from backend.app.agent.recommendations import (
    extract_recent_recommendations,
)
from backend.app.models import User
from backend.app.schemas.conversation import (
    ChatExecutionMetrics,
    ChatRequest,
    ChatResponse,
    ConversationContext,
    ConversationCreate,
)
from backend.app.security.tokens import (
    TokenValidationError,
    decode_access_token,
)
from backend.app.services.address_service import list_addresses
from backend.app.services.chat_cart_service import process_cart_turn
from backend.app.services.chat_checkout_service import process_checkout_turn
from backend.app.services.conversation_service import (
    ConversationConflictError,
    append_conversation_messages,
    create_conversation,
    get_owned_conversation,
    require_active_conversation,
)
from backend.app.services.meal_context_service import requests_meal_context
from backend.app.services.order_preference_service import load_order_preferences


class ChatAuthenticationError(ValueError):
    """Invalid chat authentication context."""


class ChatExecutionError(ValueError):
    """Agent execution did not produce a usable response."""


def validate_chat_identity(
    user: User,
    access_token: str,
) -> UUID:
    """Bind the authenticated account to the MCP token."""

    try:
        token_user_id = decode_access_token(
            access_token
        )

    except TokenValidationError as exc:
        raise ChatAuthenticationError(
            "Invalid chat authentication"
        ) from exc

    if (
        token_user_id != user.id
        or not user.is_active
    ):
        raise ChatAuthenticationError(
            "Invalid chat authentication"
        )

    return token_user_id


async def process_chat(
    db: Session,
    user: User,
    access_token: str,
    request: ChatRequest,
) -> ChatResponse:
    """Execute and atomically persist one chat turn."""

    try:
        user_id = validate_chat_identity(
            user,
            access_token,
        )

        conversation_id = request.conversation_id

        if (
            conversation_id is None
            and request.expected_version is not None
        ):
            raise ConversationConflictError(
                "A version requires an existing conversation"
            )

        expected_version = 1

        context = ConversationContext()

        history = []

        if conversation_id is not None:
            conversation = get_owned_conversation(
                db,
                user,
                conversation_id,
            )

            require_active_conversation(
                conversation
            )

            if (
                request.expected_version is not None
                and request.expected_version != conversation.version
            ):
                raise ConversationConflictError(
                    "Conversation changed. Refresh and retry."
                )

            expected_version = conversation.version

            context = ConversationContext.model_validate(
                conversation.context
            )

            history = load_agent_history(
                db,
                user,
                conversation_id,
                secrets=(access_token,),
            )

        checkout_result = process_checkout_turn(
            db,
            user,
            access_token,
            request,
            context,
            expected_version,
        )

        if checkout_result is not None:
            return checkout_result

        cart_result = process_cart_turn(
            db,
            user,
            access_token,
            request,
            context,
            expected_version,
        )

        if cart_result is not None:
            return cart_result

        order_preferences = load_order_preferences(db, user_id)

        default_city = None

        if requests_meal_context(request.message):
            addresses = list_addresses(db, user_id)

            default_city = next(
                (
                    address.city
                    for address in addresses
                    if address.is_default
                ),
                None,
            )

        # Release the read transaction before
        # awaiting the external language model.
        db.rollback()

        if context.needs_clarification:
            result = build_initial_state(
                request.message,
                history=history,
                secrets=(access_token,),
            )

            result["conversation_context"] = context

            result["stop_reason"] = (
                "clarification_required"
            )

            result["final_response"] = (
                "This conversation contains unresolved "
                "safety or preference requirements. "
                "Please start a new conversation and "
                "restate your complete request. "
                "Unsupported allergies cannot be verified "
                "by the catalogue."
            )

        elif not history and re.fullmatch(
            r"(?:please\\s+)?(?:something|anything)\\s+"
            r"(?:nice|good|tasty)(?:\\s+please)?[.!?]?",
            request.message.strip(),
            flags=re.IGNORECASE,
        ):
            result = build_initial_state(
                request.message,
                history=history,
                secrets=(access_token,),
            )

            result["conversation_context"] = context
            result["stop_reason"] = "clarifying_question"
            result["final_response"] = (
                "What would you prefer: a snack, "
                "a main meal, or a dessert?"
            )

        else:
            result = await run_agent(
                access_token,
                request.message,
                history=history,
                context=context,
                **(
                    {"order_preferences": order_preferences}
                    if order_preferences.has_history
                    else {}
                ),
                **(
                    {"default_city": default_city}
                    if default_city is not None
                    else {}
                ),
            )

        final_response = result.get(
            "final_response"
        )

        stop_reason = result.get(
            "stop_reason"
        )

        updated_context = result.get(
            "conversation_context"
        )

        if not (
            isinstance(final_response, str)
            and final_response.strip()
            and isinstance(stop_reason, str)
            and isinstance(
                updated_context,
                ConversationContext,
            )
        ):
            raise ChatExecutionError(
                "Incomplete agent response"
            )

        recommendations = []
        verified_order = False

        if stop_reason == "clarification_required":
            updated_context = (
                updated_context.model_copy(
                    update={
                        "needs_clarification": True,
                        "recent_recommendations": [],
                        "pending_confirmation_id": None,
                    }
                )
            )

        elif stop_reason == "completed":
            discovered = (
                extract_recent_recommendations(
                    result["messages"],
                    secrets=(access_token,),
                )
            )

            if discovered is not None:
                recommendations = discovered

                displayed_ids = re.findall(
                    r"(?m)^[ \t]*- Dish ID: (D[0-9]{4})[ \t]*$",
                    final_response,
                )

                verified_order = (
                    result.get("grounded_response_generated") is True
                    and bool(discovered)
                    and displayed_ids == [
                        item.dish_id
                        for item in discovered
                    ]
                )

                updated_context = (
                    updated_context.model_copy(
                        update={
                            "recent_recommendations": (
                                recommendations
                            )
                        }
                    )
                )

        updated_context = updated_context.model_copy(
            update={
                "recommendation_order_verified": verified_order,
            }
        )

        records = encode_completed_turn(
            request.message,
            final_response,
            secrets=(access_token,),
        )

        public_response = records[1].payload[
            "data"
        ]["content"]

        execution = ChatExecutionMetrics(
            input_tokens=result.get("input_tokens", 0),
            output_tokens=result.get("output_tokens", 0),
            model_calls_with_usage=result.get(
                "model_calls_with_usage", 0
            ),
            iteration_count=result["iteration_count"],
            tool_call_count=result["tool_call_count"],
            stop_reason=stop_reason,
        )

        # Recheck identity after the external call.
        current_user = db.get(
            User,
            user_id,
            populate_existing=True,
        )

        if current_user is None:
            raise ChatAuthenticationError(
                "Invalid chat authentication"
            )

        validate_chat_identity(
            current_user,
            access_token,
        )

        if conversation_id is None:
            created = create_conversation(
                db,
                current_user,
                ConversationCreate(),
                commit=False,
            )

            conversation_id = created.id
            expected_version = created.version

        # The existing append operation acquires
        # the row lock, checks the version, and
        # commits the entire turn atomically.
        saved = append_conversation_messages(
            db,
            current_user,
            conversation_id,
            expected_version=expected_version,
            messages=records,
            context=updated_context,
        )

        return ChatResponse(
            conversation=saved,
            response=public_response,
            execution=execution,
            recommendations=recommendations,
        )

    except Exception:
        db.rollback()
        raise
