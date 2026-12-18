from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.analysis_schemas import PublicUrl
from app.text_validation import safe_text

Text = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=3000),
    AfterValidator(safe_text),
]
ShortText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
    AfterValidator(safe_text),
]
ClaimType = Literal["fact", "interpretation"]
Dimension = Literal[
    "products_features",
    "target_customers",
    "pricing",
    "positioning",
    "differentiators",
    "strengths",
    "weaknesses",
    "go_to_market",
]
DIMENSIONS: tuple[Dimension, ...] = (
    "products_features",
    "target_customers",
    "pricing",
    "positioning",
    "differentiators",
    "strengths",
    "weaknesses",
    "go_to_market",
)


class ReportModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Fact(ReportModel):
    claim: Text
    source_url: PublicUrl


class Profile(ReportModel):
    name: ShortText
    website: PublicUrl | None
    summary: Text
    facts: list[Fact] = Field(max_length=12)


class Cell(ReportModel):
    value: Text
    source_urls: list[PublicUrl] = Field(max_length=6)
    type: ClaimType


class Comparison(ReportModel):
    dimension: Dimension
    customer: Cell
    competitor_1: Cell
    competitor_2: Cell


class Insight(ReportModel):
    point: Text
    type: ClaimType
    source_urls: list[PublicUrl] = Field(max_length=6)


class Swot(ReportModel):
    strengths: list[Insight] = Field(max_length=8)
    weaknesses: list[Insight] = Field(max_length=8)
    opportunities: list[Insight] = Field(max_length=8)
    threats: list[Insight] = Field(max_length=8)


class Recommendation(ReportModel):
    priority: int = Field(ge=1, le=5, strict=True)
    action: Text
    rationale: Text
    expected_impact: Text


class ReportSource(ReportModel):
    url: PublicUrl
    title: ShortText
    fetched_at: AwareDatetime


class Report(ReportModel):
    executive_summary: Text
    profiles: list[Profile] = Field(min_length=3, max_length=3)
    comparison_table: list[Comparison] = Field(min_length=8, max_length=8)
    key_differentiators: list[Insight] = Field(max_length=12)
    swot: Swot
    market_gaps: list[Insight] = Field(max_length=12)
    recommendations: list[Recommendation] = Field(min_length=1, max_length=8)
    limitations: list[Text] = Field(min_length=1, max_length=20)
    sources: list[ReportSource] = Field(max_length=100)

    @model_validator(mode="after")
    def complete_dimensions_and_unique_sources(self) -> Self:
        if {row.dimension for row in self.comparison_table} != set(DIMENSIONS):
            raise ValueError("Include every comparison dimension exactly once")
        urls = [str(source.url) for source in self.sources]
        if len(urls) != len(set(urls)):
            raise ValueError("Report source URLs must be unique")
        return self
