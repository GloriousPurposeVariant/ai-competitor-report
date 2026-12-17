from typing import Any

from app.analysis_schemas import CompanyInput, CompetitorInput
from app.callback_schemas import Source
from app.report_schemas import Cell, Insight, Report, ReportSource

EVIDENCE_WARNING = (
    "Some claims or citations were removed because they lacked collected source evidence."
)


def validate_report(
    payload: dict[str, Any], sources: list[Source], research: dict[str, Any]
) -> Report:
    report = Report.model_validate(payload)
    company = CompanyInput.model_validate(research["company"])
    competitors = [CompetitorInput.model_validate(value) for value in research["competitors"]]
    expected: list[CompanyInput | CompetitorInput] = [company, *competitors]
    if len(expected) != 3:
        raise ValueError("Expected three researched companies")
    for profile, requested in zip(report.profiles, expected, strict=True):
        # URL fragments never reach HTTP servers; n8n removes them before research.
        reported_url = str(profile.website).split("#", 1)[0] if profile.website else None
        requested_url = str(requested.website).split("#", 1)[0] if requested.website else None
        if profile.name.casefold() != requested.name.casefold() or reported_url != requested_url:
            raise ValueError("Report profiles must match the requested companies in order")
    evidence = {
        str(source.url): source for source in sources if source.snippet and source.snippet.strip()
    }
    if len({str(source.url) for source in sources}) != len(sources):
        raise ValueError("Collected source URLs must be unique")
    flagged = any(str(source.url) not in evidence for source in report.sources)

    for profile in report.profiles:
        original = profile.facts
        profile.facts = [fact for fact in original if str(fact.source_url) in evidence]
        flagged |= len(profile.facts) != len(original)

    def clean_cell(cell: Cell) -> None:
        nonlocal flagged
        urls = [url for url in cell.source_urls if str(url) in evidence]
        flagged |= len(urls) != len(cell.source_urls)
        cell.source_urls = urls
        if cell.value.casefold() == "unavailable":
            cell.value, cell.source_urls = "unavailable", []
        elif cell.type == "fact" and not urls:
            cell.value = "unavailable"
            flagged = True

    for row in report.comparison_table:
        for cell in (row.customer, row.competitor_1, row.competitor_2):
            clean_cell(cell)

    def clean_insights(values: list[Insight]) -> list[Insight]:
        nonlocal flagged
        accepted = []
        for insight in values:
            urls = [url for url in insight.source_urls if str(url) in evidence]
            flagged |= len(urls) != len(insight.source_urls)
            insight.source_urls = urls
            if insight.type == "fact" and not urls:
                flagged = True
            else:
                accepted.append(insight)
        return accepted

    report.key_differentiators = clean_insights(report.key_differentiators)
    report.market_gaps = clean_insights(report.market_gaps)
    for dimension in ("strengths", "weaknesses", "opportunities", "threats"):
        setattr(report.swot, dimension, clean_insights(getattr(report.swot, dimension)))
    # Source metadata comes from collection, never from model-generated metadata.
    report.sources = [
        ReportSource(url=source.url, title=source.title, fetched_at=source.fetched_at)
        for source in evidence.values()
    ]
    if flagged:
        report.limitations = [*report.limitations[:19], EVIDENCE_WARNING]
    return report
