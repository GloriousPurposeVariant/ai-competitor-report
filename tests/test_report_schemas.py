import pytest
from pydantic import ValidationError

from app.callback_schemas import Source
from app.report_schemas import Report
from tests.report_factory import sample_report


def test_complete_report_accepts_unavailable_without_invented_sources():
    report = Report.model_validate(sample_report())
    assert len(report.profiles) == 3 and len(report.comparison_table) == 8
    assert report.sources == []


@pytest.mark.parametrize("invalid", ["bad\x00text", "bad\ud800text"])
def test_report_and_evidence_reject_text_postgres_cannot_store(invalid):
    payload = sample_report()
    payload["executive_summary"] = invalid
    with pytest.raises(ValidationError):
        Report.model_validate(payload)
    with pytest.raises(ValidationError):
        Source(
            url="https://example.com",
            title="Example",
            fetched_at="2026-12-17T12:00:00Z",
            snippet=invalid,
        )


@pytest.mark.parametrize(
    "change",
    [
        "profile_count",
        "missing_dimension",
        "duplicate_dimension",
        "priority",
        "unknown_field",
        "private_url",
        "duplicate_source",
        "empty_limitations",
    ],
)
def test_report_rejects_invalid_structure(change):
    payload = sample_report()
    if change == "profile_count":
        payload["profiles"].pop()
    elif change == "missing_dimension":
        payload["comparison_table"].pop()
    elif change == "duplicate_dimension":
        payload["comparison_table"][0]["dimension"] = "pricing"
    elif change == "priority":
        payload["recommendations"][0]["priority"] = 6
    elif change == "unknown_field":
        payload["invented_section"] = []
    elif change == "private_url":
        payload["profiles"][0]["website"] = "http://127.0.0.1/"
    elif change == "duplicate_source":
        payload["sources"] = [
            {"url": "https://a.example.com", "title": "A", "fetched_at": "2026-12-17T12:00:00Z"}
        ] * 2
    else:
        payload["limitations"] = []
    with pytest.raises(ValidationError):
        Report.model_validate(payload)
