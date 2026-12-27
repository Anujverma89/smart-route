import re
from dataclasses import dataclass, field
from typing import Any, Literal

from src.core.agent.address import mask_address
from src.core.agent.language import detect_language

PHONE_NUMBER = re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")

# closed: the shipment had no open NDR when the conversation started.
Status = Literal["active", "handed_off", "opted_out", "closed"]


@dataclass
class PendingAction:
    """A change the customer has asked for but not yet confirmed."""

    name: str
    arguments: dict[str, Any]
    proposed_on_turn: int
    idempotency_key: str


@dataclass
class Conversation:
    """State of one customer conversation. The phone number is left out on purpose."""

    awb: str
    brand: str
    customer_name: str
    language: str | None
    reason_code: str
    courier_remark: str
    city: str
    cod_amount: int
    items: list[str]

    status: Status = "active"
    handoff_reason: str | None = None
    # False means the TMS still has to be told about the opt-out.
    opt_out_synced: bool = False
    reminder_sent: bool = False
    turn: int = 0
    pending: PendingAction | None = None
    # Address details collected so far, while the customer is still sending the rest.
    address_draft: dict[str, str] = field(default_factory=dict)
    # The address detail we asked for last: line1, landmark or pincode.
    awaiting: str | None = None
    # Changes written to the TMS, as {"name", "arguments"}.
    completed_actions: list[dict[str, Any]] = field(default_factory=list)
    # Turns in a row in which the model could not tell what the customer wants.
    unclear_turns: int = 0
    messages: list[dict[str, str]] = field(default_factory=list)

    @classmethod
    def from_ndr(cls, event: dict[str, Any]) -> "Conversation":
        return cls(
            awb=event["awb"],
            brand=event["brand"],
            customer_name=event["customer"]["name"],
            language=event["customer"]["preferred_language"],
            reason_code=event["reason_code"],
            courier_remark=event["courier_remark"],
            city=event["address"]["city"],
            cod_amount=event["cod_amount"],
            items=[item["name"] for item in event["items"]],
        )

    def add_customer_message(self, text: str) -> None:
        self.turn += 1
        self.language = detect_language(text, self.language)
        self.messages.append(
            {"role": "user", "content": PHONE_NUMBER.sub("[phone number]", text)}
        )

    def add_reply(self, text: str) -> None:
        self.messages.append({"role": "assistant", "content": text})

    @property
    def customer_messages(self) -> list[str]:
        """What the customer wrote, newest first."""
        return [m["content"] for m in reversed(self.messages) if m["role"] == "user"]

    def messages_for_model(self) -> list[dict[str, str]]:
        """Return the messages without the customer's name, phone number or address.

        Addresses are read in code, so the model does not need them. Phone numbers are
        already masked when a message is added.
        """
        details = set(self.address_draft.values())
        for action in self.completed_actions:
            if action["name"] == "address":
                details.update(
                    action["arguments"][name] for name in ("line1", "landmark", "pincode")
                )
        names = (self.customer_name, *self.customer_name.split())

        masked = []
        for message in self.messages:
            text = message["content"]
            for detail in sorted(filter(None, details), key=len, reverse=True):
                text = re.sub(re.escape(detail), "[address]", text, flags=re.I)
            text = mask_address(text)
            for name in names:
                text = re.sub(rf"\b{re.escape(name)}\b", "[name]", text)
            masked.append({**message, "content": text})
        return masked

    def hand_off(self, reason: str) -> None:
        self.status = "handed_off"
        self.handoff_reason = reason
        self.pending = None
