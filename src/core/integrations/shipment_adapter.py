from datetime import date, datetime, timedelta, timezone

import httpx
from fastapi import Depends

from src.config.http_client import get_http_client
from src.core.integrations.base_adapter import BaseTMSAdapter, path_segment
from src.shared.constants import (
    GET_SHIPMENT,
    OPT_OUT_SHIPMENT,
    REATTEMPT_ALLOWED_SLOTS,
    REATTEMPT_DATE_RANGE_DAYS,
    REATTEMPT_SHIPMENT,
    REQUEST_RTO,
    UPDATE_PAYMENT_MODE,
    UPDATE_SHIPMENT_ADDRESS,
)

IST = timezone(timedelta(hours=5, minutes=30))
SUNDAY = 6


class ShipmentAdapter(BaseTMSAdapter):
    async def get_shipment(self, awb: str, api_key: str) -> dict:
        return await self._get(f"{GET_SHIPMENT}{path_segment(awb)}", api_key)

    async def reattempt(
        self,
        awb: str,
        api_key: str,
        *,
        delivery_date: date,
        slot: str,
        note: str = "",
        idempotency_key: str | None = None,
    ) -> dict:
        """Reschedule delivery. Raises ValueError for a date or slot not allowed.

        The default idempotency key is the same for the same AWB, date and slot,
        so repeating a booking after a crash or a duplicate agent call cannot
        send the courier twice. A different date or slot counts as a new booking.
        """
        validate_reattempt(delivery_date, slot)
        if idempotency_key is None:
            idempotency_key = f"reattempt:{awb.strip()}:{delivery_date}:{slot}"
        return await self._post(
            f"{REATTEMPT_SHIPMENT}{path_segment(awb)}/reattempt",
            api_key,
            {"date": delivery_date.isoformat(), "slot": slot, "note": note},
            idempotency_key,
        )

    async def update_address(
        self,
        awb: str,
        api_key: str,
        *,
        line1: str,
        landmark: str,
        city: str,
        pincode: str,
        idempotency_key: str | None = None,
    ) -> dict:
        """Update the address. Check the pincode with PincodeAdapter first."""
        return await self._post(
            f"{UPDATE_SHIPMENT_ADDRESS}{path_segment(awb)}/address",
            api_key,
            {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode},
            idempotency_key,
        )

    async def switch_to_prepaid(
        self, awb: str, api_key: str, *, idempotency_key: str | None = None
    ) -> dict:
        """Change the payment mode to prepaid, the only mode the API documents."""
        return await self._post(
            f"{UPDATE_PAYMENT_MODE}{path_segment(awb)}/payment-mode",
            api_key,
            {"mode": "prepaid"},
            idempotency_key,
        )

    async def request_rto(
        self, awb: str, api_key: str, *, reason: str, idempotency_key: str | None = None
    ) -> dict:
        """Return the shipment to its origin."""
        return await self._post(
            f"{REQUEST_RTO}{path_segment(awb)}/rto",
            api_key,
            {"reason": reason},
            idempotency_key,
        )

    async def opt_out(
        self, awb: str, api_key: str, *, idempotency_key: str | None = None
    ) -> dict:
        """Record that the customer asked to stop receiving messages."""
        return await self._post(
            f"{OPT_OUT_SHIPMENT}{path_segment(awb)}/opt-out",
            api_key,
            {},
            idempotency_key,
        )


def validate_reattempt(delivery_date: date, slot: str) -> None:
    today = datetime.now(IST).date()
    last_day = today + timedelta(days=REATTEMPT_DATE_RANGE_DAYS)
    if not today <= delivery_date <= last_day:
        raise ValueError(f"Re-attempt date must be from {today} to {last_day} (IST)")
    if delivery_date.weekday() == SUNDAY:
        raise ValueError("Re-attempt date cannot be a Sunday")
    if slot not in REATTEMPT_ALLOWED_SLOTS:
        raise ValueError(f"Slot must be one of: {', '.join(REATTEMPT_ALLOWED_SLOTS)}")


def get_shipment_adapter(
    client: httpx.AsyncClient = Depends(get_http_client),
) -> ShipmentAdapter:
    return ShipmentAdapter(client)
