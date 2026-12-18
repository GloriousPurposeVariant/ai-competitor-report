from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr


class ConnectionDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: Literal["gmail", "brevo"]
    sender_email: str
    status: Literal["active", "revoked", "error"]
    created_at: datetime
    updated_at: datetime


class GmailStart(BaseModel):
    authorization_url: str
    expires_in: int


class BrevoConnectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    api_key: SecretStr = Field(min_length=16, max_length=4096)
    sender_email: EmailStr
