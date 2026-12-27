import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from src.core.agent.conversation import Conversation
from src.core.agent.language import (
    find_day_offsets,
    find_pincode,
    find_slots,
    is_affirmative,
    is_stop,
)
from src.core.agent.messages import render
from src.core.agent.prompt import build_system_prompt
from src.core.agent.tool_registry import TOOLS, DeliveryTools, reason_question
from src.core.integrations.base_adapter import TMSError
from src.core.integrations.shipment_adapter import IST

logger = logging.getLogger(__name__)

# A longer message with a pincode probably has other address details too.
MAX_PINCODE_REPLY_WORDS = 5

Generate = Callable[..., Awaitable[Any]]


class AgentOrchestrator:
    """Runs one customer conversation.

    Methods return the text to send, or None when nothing may be sent. The caller sends
    it, so the model never sees or chooses the recipient. Handle one message at a time
    per shipment, and save the conversation after each call.
    """

    def __init__(self, generate: Generate, tools: DeliveryTools):
        self.generate = generate
        self.tools = tools

    def start(self, conversation: Conversation) -> str:
        """Build the first message to the customer."""
        return self._reply(
            conversation,
            render(
                "opening",
                conversation.language,
                name=conversation.customer_name,
                brand=conversation.brand,
                items=", ".join(conversation.items),
                question=reason_question(conversation),
            ),
        )

    def handle_silence(self, conversation: Conversation) -> str | None:
        """Send one reminder. If there is still no reply, hand over to the desk."""
        if conversation.status != "active":
            return None
        if conversation.reminder_sent:
            conversation.hand_off("Customer did not reply to the reminder")
            return None
        conversation.reminder_sent = True
        return self._reply(
            conversation,
            render(
                "reminder",
                conversation.language,
                brand=conversation.brand,
                question=reason_question(conversation),
            ),
        )

    async def handle_message(self, conversation: Conversation, text: str) -> str | None:
        if conversation.status == "opted_out":
            return None

        conversation.add_customer_message(text)
        # Checked before the status: STOP counts whoever is replying.
        if is_stop(text):
            return self._reply(conversation, await self._opt_out(conversation))
        if conversation.status != "active":
            return None

        name, arguments = _obvious_tool(conversation, text)
        if name is None:
            name, arguments = await self._choose_tool(conversation)
        reply = await self.tools.execute(conversation, name, arguments)
        return self._reply(conversation, reply)

    async def _choose_tool(
        self, conversation: Conversation
    ) -> tuple[str | None, dict[str, Any]]:
        system = build_system_prompt(conversation, datetime.now(IST).date())
        response = await self.generate(
            messages=[{"role": "system", "content": system}, *conversation.messages],
            tools=TOOLS,
        )
        calls = response.message.tool_calls
        if not calls:
            return None, {}
        return calls[0].function.name, dict(calls[0].function.arguments)

    async def _opt_out(self, conversation: Conversation) -> str:
        # Block messages first, so a TMS failure cannot leave the customer opted in.
        conversation.status = "opted_out"
        conversation.pending = None
        try:
            await self.tools.shipments.opt_out(
                conversation.awb,
                self.tools.api_key,
                idempotency_key=f"opt-out:{conversation.awb}",
            )
            conversation.opt_out_synced = True
        except TMSError as exc:
            logger.error("Opt-out not saved in TMS for %s: %s", conversation.awb, exc)
        return render("opted_out", conversation.language)

    def _reply(self, conversation: Conversation, text: str) -> str:
        conversation.add_reply(text)
        return text


def _obvious_tool(
    conversation: Conversation, text: str
) -> tuple[str | None, dict[str, Any]]:
    """Handle replies with one clear meaning in code: faster, free and repeatable.

    A wrong guess here is harmless, as every change is still confirmed by the customer.
    """
    if conversation.pending and is_affirmative(text):
        return "confirm_action", {}
    pincode = find_pincode(text)
    if pincode and conversation.address_draft.get("line1"):
        if len(text.split()) <= MAX_PINCODE_REPLY_WORDS:
            return "propose_address", {"pincode": pincode}
    has_digits = any(c.isdecimal() for c in text)
    days = find_day_offsets(text, datetime.now(IST).date())
    if len(days) == 1 and len(find_slots(text)) == 1 and not has_digits:
        return "propose_reattempt", {}
    return None, {}
