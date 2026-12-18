import pytest

from app.callback_schemas import Source
from app.report_evidence import EVIDENCE_WARNING, validate_report
from tests.report_factory import sample_report


@pytest.fixture
def research_context():
    return {
        "company": {"name": "A", "website": "https://a.example.com"},
        "competitors": [
            {"name": name, "website": f"https://{name.lower()}.example.com"} for name in ("B", "C")
        ],
    }


@pytest.fixture
def evidence():
    return [
        Source(
            url="https://a.example.com/pricing",
            title="Collected pricing",
            fetched_at="2026-12-17T12:00:00Z",
            snippet="Free plan available.",
        )
    ]


def test_facts_need_collected_evidence_and_model_metadata_is_replaced(research_context, evidence):
    payload = sample_report()
    url = str(evidence[0].url)
    payload["profiles"][0]["facts"] = [{"claim": "Free plan available", "source_url": url}]
    payload["sources"] = [
        {"url": url, "title": "Invented title", "fetched_at": "2000-01-01T00:00:00Z"}
    ]
    payload["comparison_table"][2]["customer"] = {
        "value": "Free plan",
        "source_urls": [url],
        "type": "fact",
    }
    report = validate_report(payload, evidence, research_context)
    assert report.profiles[0].facts[0].claim == "Free plan available"
    assert report.sources[0].title == "Collected pricing"
    assert report.sources[0].fetched_at.year == 2026
    assert report.comparison_table[2].customer.value == "Free plan"
    assert EVIDENCE_WARNING not in report.limitations


def test_unsupported_facts_are_removed_and_cells_become_unavailable(research_context, evidence):
    payload = sample_report()
    invented = "https://invented.example.com/"
    payload["profiles"][0]["facts"] = [{"claim": "Market leader", "source_url": invented}]
    payload["comparison_table"][0]["customer"] = {
        "value": "Market leader",
        "source_urls": [],
        "type": "fact",
    }
    payload["key_differentiators"] = [
        {"point": "Market leader", "source_urls": [invented], "type": "fact"}
    ]
    payload["market_gaps"] = [
        {
            "point": "Possible research opportunity",
            "source_urls": [invented],
            "type": "interpretation",
        }
    ]
    payload["swot"]["strengths"] = [{"point": "Leading growth", "source_urls": [], "type": "fact"}]
    report = validate_report(payload, evidence, research_context)
    assert report.profiles[0].facts == []
    assert report.comparison_table[0].customer.value == "unavailable"
    assert report.key_differentiators == [] and report.swot.strengths == []
    assert (
        report.market_gaps[0].type == "interpretation" and report.market_gaps[0].source_urls == []
    )
    assert EVIDENCE_WARNING in report.limitations


def test_metadata_without_collected_text_cannot_back_facts(research_context, evidence):
    payload = sample_report()
    evidence[0].snippet = None
    payload["profiles"][0]["facts"] = [{"claim": "Free plan", "source_url": str(evidence[0].url)}]
    report = validate_report(payload, evidence, research_context)
    assert report.profiles[0].facts == [] and report.sources == []


def test_workflow_may_remove_fragments_from_company_websites(research_context, evidence):
    for company in [research_context["company"], *research_context["competitors"]]:
        company["website"] += "/#pricing"
    report = validate_report(sample_report(), evidence, research_context)
    assert str(report.profiles[0].website) == "https://a.example.com/"


def test_description_only_company_keeps_its_missing_website(research_context, evidence):
    research_context["company"] = {"name": "A", "description": "Research tools"}
    payload = sample_report()
    payload["profiles"][0]["website"] = None
    assert validate_report(payload, evidence, research_context).profiles[0].website is None


@pytest.mark.parametrize(
    "change", ["name", "website", "path", "query", "company_count", "duplicate_evidence"]
)
def test_mismatched_profiles_and_duplicate_collection_fail(research_context, evidence, change):
    payload = sample_report()
    if change == "name":
        payload["profiles"][0]["name"] = "Different customer"
    elif change == "website":
        payload["profiles"][0]["website"] = "https://different.example.com"
    elif change in {"path", "query"}:
        payload["profiles"][0]["website"] += "product" if change == "path" else "?product=other"
    elif change == "company_count":
        research_context["competitors"].pop()
    else:
        evidence.append(evidence[0])
    with pytest.raises(ValueError):
        validate_report(payload, evidence, research_context)
