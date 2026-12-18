import hashlib
import hmac
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    SecretStr,
    TypeAdapter,
    field_validator,
)

from app.analysis_schemas import PublicUrl
from app.text_validation import safe_text


class CallbackIdentity(BaseModel):
    analysis_id: UUID


class CallbackBase(CallbackIdentity):
    model_config = ConfigDict(extra="forbid")
    n8n_execution_id: str | None = Field(default=None, max_length=128, pattern=r"^[\w-]+$")


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: PublicUrl
    title: str = Field(min_length=1, max_length=500)
    fetched_at: AwareDatetime
    snippet: str | None = Field(default=None, max_length=5000)

    @field_validator("title", "snippet")
    @classmethod
    def require_database_safe_text(cls, value: str | None) -> str | None:
        return safe_text(value) if value is not None else None


class CompletedCallback(CallbackBase):
    status: Literal["completed"]
    # Domain validation needs the stored research input and collected evidence.
    report_json: dict[str, JsonValue] = Field(min_length=1)
    # Accept the old transport field, but always render from validated JSON.
    report_markdown: str | None = Field(default=None, min_length=1, max_length=256_000)
    sources: list[Source] = Field(max_length=100)


class FailedCallback(CallbackBase):
    status: Literal["failed"]
    error_code: Literal["llm_error", "research_failed", "n8n_failed", "invalid_report"]


CallbackResult = Annotated[CompletedCallback | FailedCallback, Field(discriminator="status")]
callback_adapter: TypeAdapter[CompletedCallback | FailedCallback] = TypeAdapter(CallbackResult)


def sign_callback(body: bytes, secret: SecretStr) -> str:
    digest = hmac.new(secret.get_secret_value().encode(), body, hashlib.sha256).hexdigest()
    return "sha256=" + digest


def verify_callback(body: bytes, signature: str | None, secret: SecretStr) -> bool:
    if signature is None or re.fullmatch(r"sha256=[0-9a-f]{64}", signature) is None:
        return False
    return hmac.compare_digest(signature, sign_callback(body, secret))
