from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeliveryAccepted(BaseModel):
    delivery_id: UUID
    status: Literal["queued"] = "queued"


class DeliveryDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    analysis_id: UUID
    connection_id: UUID
    sender_email: str
    recipient_email: str
    status: Literal["queued", "sending", "sent", "failed"]
    provider_message_id: str | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    sent_at: datetime | None
