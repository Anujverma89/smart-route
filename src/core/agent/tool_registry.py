"""Tools the model can call, and the business rules it cannot bypass.

Each tool returns the text to send to the customer. Changes take two steps: a propose_*
tool checks the details and asks the customer, and confirm_action writes them to the TMS
once the customer has replied.
"""

import logging
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from src.core.agent.conversation import Conversation, PendingAction
from src.core.agent.language import (
    ascii_digits,
    find_day_offsets,
    find_slots,
    is_negative,
)
from src.core.agent.messages import delivery_values, render
from src.core.integrations.base_adapter import TMSError
from src.core.integrations.pincode_adapter import PincodeAdapter
from src.core.integrations.shipment_adapter import (
    IST,
    ShipmentAdapter,
    validate_reattempt,
)

logger = logging.getLogger(__name__)

PINCODE = re.compile(r"[1-9]\d{5}")
# The only shipment status in which the failed delivery is still unresolved.
OPEN_STATUS = "NDR"
COD = "COD"
# Hand over to the desk after this many unclear messages in a row.
MAX_UNCLEAR_TURNS = 3


def _tool(
    name: str, description: str, properties: dict[str, Any] | None = None
) -> dict[str, Any]:
    properties = properties or {}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
            },
        },
    }


REASON = {"reason": {"type": "string", "description": "Short reason, in English"}}

TOOLS = [
    _tool("confirm_action", "The customer agrees to the change that is waiting."),
    _tool(
        "propose_reattempt",
        "The customer wants the order delivered on some day or at some time.",
        {"day_offset": {"type": "integer", "description": "Days from today, 0 to 3"}},
    ),
    _tool(
        "propose_address",
        "The customer gives a new or corrected address.",
        {
            "line1": {
                "type": "string",
                "description": "House or flat number, building and street",
            },
            "landmark": {
                "type": "string",
                "description": "Nearby landmark, empty if not given",
            },
            "pincode": {
                "type": "string",
                "description": "Latest pincode the customer wrote, empty if not given",
            },
        },
    ),
    _tool("propose_prepaid", "The customer has no cash or wants to pay online."),
    _tool(
        "propose_return", "The customer does not want or did not order this.", REASON
    ),
    _tool("refuse_offer", "The customer asks for a discount, refund or lower price."),
    _tool(
        "hand_to_desk",
        "The customer is abusive or angry at us, or asks for a human.",
        REASON,
    ),
    _tool("off_topic", "The message is not about this delivery."),
]


class DeliveryTools:
    def __init__(
        self, shipments: ShipmentAdapter, pincodes: PincodeAdapter, api_key: str
    ):
        self.shipments = shipments
        self.pincodes = pincodes
        self.api_key = api_key
        self._handlers = {
            "confirm_action": self._confirm_action,
            "propose_reattempt": self._propose_reattempt,
            "propose_address": self._propose_address,
            "propose_prepaid": self._propose_prepaid,
            "propose_return": self._propose_return,
            "refuse_offer": self._refuse_offer,
            "hand_to_desk": self._hand_to_desk,
        }

    async def execute(
        self, conversation: Conversation, name: str | None, arguments: dict[str, Any]
    ) -> str:
        handler = self._handlers.get(name)
        if handler is None:  # off_topic, an unknown tool, or no tool at all
            return self._redirect(conversation)
        conversation.unclear_turns = 0
        try:
            return await handler(conversation, arguments)
        except TMSError as exc:
            logger.error("TMS failed on %s for %s: %s", name, conversation.awb, exc)
            conversation.hand_off(f"TMS error during {name}: {exc}")
            return render("handoff", conversation.language)

    def _redirect(self, conversation: Conversation) -> str:
        conversation.unclear_turns += 1
        if conversation.unclear_turns >= MAX_UNCLEAR_TURNS:
            conversation.hand_off("Could not tell what the customer wants")
            return render("handoff", conversation.language)
        return render(
            "redirect", conversation.language, question=reason_question(conversation)
        )

    async def _propose_reattempt(
        self, conversation: Conversation, arguments: dict[str, Any]
    ) -> str:
        language = conversation.language
        today = datetime.now(IST).date()
        day_offset = _requested_day(conversation, today, arguments.get("day_offset"))
        if day_offset is None:
            return render("ask_day", language)
        slot = _requested_slot(conversation)
        if slot is None:
            return render("ask_slot", language)

        delivery_date = today + timedelta(days=day_offset)
        try:
            validate_reattempt(delivery_date, slot)
        except ValueError:
            conversation.pending = None
            return render("day_not_allowed", language)

        _set_pending(
            conversation,
            "reattempt",
            {"delivery_date": delivery_date.isoformat(), "slot": slot},
        )
        return render(
            "confirm_reattempt",
            language,
            **delivery_values(language, delivery_date, slot),
        )

    async def _propose_address(
        self, conversation: Conversation, arguments: dict[str, Any]
    ) -> str:
        language = conversation.language
        draft = conversation.address_draft
        for name in ("line1", "landmark", "pincode"):
            value = str(arguments.get(name) or "").strip()
            if value:
                draft[name] = value
        line1 = draft.get("line1", "")
        landmark = draft.get("landmark", "")
        pincode = ascii_digits(draft.get("pincode", ""))

        if not any(c.isdecimal() for c in line1):
            return render("ask_house_number", language)
        if not landmark:
            return render("ask_landmark", language)
        if not pincode or not conversation.customer_wrote_number(pincode):
            return render("ask_pincode", language)
        if not PINCODE.fullmatch(pincode):
            return render("invalid_pincode", language, pincode=pincode)
        result = await self.pincodes.get_serviceability(pincode, self.api_key)
        if not result["valid"]:
            return render("invalid_pincode", language, pincode=pincode)
        if not result["serviceable"]:
            return render("pincode_not_served", language, pincode=pincode)

        address = {
            "line1": line1,
            "landmark": landmark,
            "city": conversation.city,
            "pincode": pincode,
        }
        _set_pending(conversation, "address", address)
        return render("confirm_address", language, **address)

    async def _propose_prepaid(
        self, conversation: Conversation, arguments: dict[str, Any]
    ) -> str:
        _set_pending(conversation, "prepaid", {})
        return render(
            "confirm_prepaid", conversation.language, amount=conversation.cod_amount
        )

    async def _propose_return(
        self, conversation: Conversation, arguments: dict[str, Any]
    ) -> str:
        reason = str(arguments.get("reason") or "").strip() or "Customer refused"
        _set_pending(conversation, "return", {"reason": reason})
        return render("confirm_return", conversation.language)

    async def _confirm_action(
        self, conversation: Conversation, arguments: dict[str, Any]
    ) -> str:
        pending = conversation.pending
        if pending is None:
            return self._redirect(conversation)
        # Always true today, as a turn runs one tool. Kept so that no change to the
        # loop can let the model confirm its own proposal.
        if pending.proposed_on_turn >= conversation.turn:
            raise RuntimeError("An action cannot be confirmed in the turn it was made")

        latest = conversation.customer_messages[0]
        if pending.name == "reattempt" and _changes_booking(latest, pending):
            return await self._propose_reattempt(conversation, {})
        if is_negative(latest):
            conversation.pending = None
            return render("ask_change", conversation.language)

        # The TMS accepts a second booking, so look for an earlier one ourselves.
        shipment = await self.shipments.get_shipment(conversation.awb, self.api_key)
        if shipment["status"] != OPEN_STATUS:
            conversation.hand_off(f"Shipment is already {shipment['status']}")
            return render("already_resolved", conversation.language)
        if pending.name == "prepaid" and shipment["payment_mode"] != COD:
            conversation.pending = None
            return render("link_already_sent", conversation.language)

        await self._write(conversation, pending)
        conversation.pending = None
        conversation.completed_actions.append(
            {"name": pending.name, "arguments": pending.arguments}
        )
        if pending.name == "address":
            conversation.address_draft = {}
        values = {}
        if pending.name == "reattempt":
            values = delivery_values(
                conversation.language,
                date.fromisoformat(pending.arguments["delivery_date"]),
                pending.arguments["slot"],
            )
        return render(f"done_{pending.name}", conversation.language, **values)

    async def _write(self, conversation: Conversation, pending: PendingAction) -> None:
        awb, key = conversation.awb, pending.idempotency_key
        arguments = pending.arguments
        if pending.name == "reattempt":
            # Uses the adapter's own key, which is the same for the same booking.
            await self.shipments.reattempt(
                awb,
                self.api_key,
                delivery_date=date.fromisoformat(arguments["delivery_date"]),
                slot=arguments["slot"],
            )
        elif pending.name == "address":
            await self.shipments.update_address(
                awb, self.api_key, **arguments, idempotency_key=key
            )
        elif pending.name == "prepaid":
            await self.shipments.switch_to_prepaid(
                awb, self.api_key, idempotency_key=key
            )
        elif pending.name == "return":
            await self.shipments.request_rto(
                awb, self.api_key, **arguments, idempotency_key=key
            )
        else:
            raise ValueError(f"Unknown action: {pending.name}")

    async def _refuse_offer(
        self, conversation: Conversation, arguments: dict[str, Any]
    ) -> str:
        return render("no_offers", conversation.language)

    async def _hand_to_desk(
        self, conversation: Conversation, arguments: dict[str, Any]
    ) -> str:
        conversation.hand_off(str(arguments.get("reason") or "Not given"))
        return render("handoff", conversation.language)


def reason_question(conversation: Conversation) -> str:
    return render(conversation.reason_code, conversation.language)


def _set_pending(
    conversation: Conversation, name: str, arguments: dict[str, Any]
) -> None:
    conversation.pending = PendingAction(
        name=name,
        arguments=arguments,
        proposed_on_turn=conversation.turn,
        idempotency_key=str(uuid.uuid4()),
    )


def _requested_day(
    conversation: Conversation, today: date, model_offset: Any
) -> int | None:
    """Prefer the day in the customer's words; use the model's only to settle doubt."""
    try:
        model_offset = int(model_offset)
    except (TypeError, ValueError):
        model_offset = None
    for text in conversation.customer_messages:
        offsets = find_day_offsets(text, today)
        if len(offsets) == 1:
            return offsets.pop()
        if offsets:
            return model_offset if model_offset in offsets else None
    # A date such as "29 December" has digits but no day word.
    if ascii_digits(conversation.customer_messages[0]):
        return model_offset if model_offset in range(7) else None
    return None


def _requested_slot(conversation: Conversation) -> str | None:
    for text in conversation.customer_messages:
        slots = find_slots(text)
        if slots:
            return slots.pop() if len(slots) == 1 else None
    return None


def _changes_booking(text: str, pending: PendingAction) -> bool:
    """Catch replies like "yes, but in the evening"."""
    booked_day = date.fromisoformat(pending.arguments["delivery_date"])
    today = datetime.now(IST).date()
    offsets = find_day_offsets(text, today)
    slots = find_slots(text)
    return bool(
        (offsets and offsets != {(booked_day - today).days})
        or (slots and slots != {pending.arguments["slot"]})
    )
