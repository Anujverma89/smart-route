from pydantic import BaseModel, Field, SecretStr


class ConversationBaseSchema(BaseModel):
    """Request body for starting a conversation about a shipment's NDR."""

    awb: str = Field(
        min_length=1,
        description="Air waybill (tracking number) of the shipment",
    )
    tms_api_key: SecretStr = Field(
        min_length=1,
        description="API key used to access the TMS sandbox",
    )


class CustomerMessageSchema(BaseModel):
    """A chat message written by the customer."""

    message: str = Field(min_length=1, max_length=4000)
