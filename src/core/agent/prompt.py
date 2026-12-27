from datetime import date, timedelta

from src.core.agent.conversation import Conversation
from src.shared.constants import REATTEMPT_DATE_RANGE_DAYS

# The model only picks a tool. Customers get the fixed texts in messages.py.
SYSTEM_PROMPT = """You sort replies from customers of Dellivery, a courier company. A delivery failed and we asked the customer what to do. Customers write in English, Hindi, Hinglish (Hindi in Roman letters) or Tamil, and can be rude.

Read the customer's last message and call exactly one tool. Never answer with text.

Personal details are hidden and shown as [name], [address], [pincode] or [phone number].

Shipment: {items} from {brand}, cash on delivery, INR {cod_amount}, {city}.
Why delivery failed: {courier_remark}
Days: {days}
Waiting for the customer to confirm: {pending}

Which tool to call:
- confirm_action: something is waiting and the customer agrees (yes, correct, haan, sahi hai, हाँ, ஆம், சரி)
- propose_reattempt: the customer wants the order and names a day or time
- propose_address: the customer says the address is wrong or incomplete, or gives an address
- propose_prepaid: the customer has no cash or asks to pay online
- propose_return: the customer does not want the order, wants to cancel, or never ordered it
- refuse_offer: the customer asks for a discount, refund, free delivery or lower price
- hand_to_desk: the customer insults us, is angry about our messages, or asks for a human
- off_topic: the message is not about this delivery
"""


def build_system_prompt(conversation: Conversation, today: date) -> str:
    pending = conversation.pending
    return SYSTEM_PROMPT.format(
        items=", ".join(conversation.items),
        brand=conversation.brand,
        cod_amount=conversation.cod_amount,
        city=conversation.city,
        courier_remark=conversation.courier_remark,
        days=describe_days(today),
        pending=pending.name if pending else "nothing",
    )


def describe_days(today: date) -> str:
    return ", ".join(
        f"{offset} = {today + timedelta(days=offset):%A %d %B}"
        for offset in range(REATTEMPT_DATE_RANGE_DAYS + 1)
    )
