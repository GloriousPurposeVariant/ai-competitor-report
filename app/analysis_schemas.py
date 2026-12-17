from ipaddress import ip_address
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    EmailStr,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)


def public_url(url: HttpUrl) -> HttpUrl:
    if url.username or url.password:
        raise ValueError("Website URLs must not contain credentials")
    host = (url.host or "").strip("[]").rstrip(".").lower()
    try:
        address = ip_address(host)
    except ValueError:
        if "." not in host or host.endswith((".localhost", ".local", ".internal")):
            raise ValueError("Use a public website hostname") from None
    else:
        if not address.is_global:
            raise ValueError("Use a public website address")
    return url


PublicUrl = Annotated[HttpUrl, AfterValidator(public_url)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)
]
Priority = Literal["pricing", "features", "positioning", "target_customers"]


class CompanyInput(BaseModel):
    name: Name
    website: PublicUrl | None = None
    description: Description | None = None

    @model_validator(mode="after")
    def require_context(self) -> Self:
        if self.website is None and self.description is None:
            raise ValueError("Provide the company's website or a short description")
        return self


class CompetitorInput(BaseModel):
    name: Name
    website: PublicUrl


class AnalysisInput(BaseModel):
    # Unknown identity fields are ignored, never used to select an owner.
    company: CompanyInput
    competitors: list[CompetitorInput] = Field(min_length=2, max_length=2)
    priorities: list[Priority] = Field(default_factory=list, max_length=4)
    recipient_email: EmailStr
