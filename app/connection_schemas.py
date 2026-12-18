from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ConnectionDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: Literal["gmail"]
    sender_email: str
    status: Literal["active", "revoked", "error"]
    created_at: datetime
    updated_at: datetime


class GmailStart(BaseModel):
    authorization_url: str
    expires_in: int
