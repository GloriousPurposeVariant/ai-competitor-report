from app.report_renderer import render_report
from app.report_schemas import Report
from tests.report_factory import sample_report


def test_rendered_formats_include_report_sections_citations_and_interpretation_labels():
    payload = sample_report()
    url = "https://a.example.com/pricing"
    payload["sources"] = [{"url": url, "title": "Pricing", "fetched_at": "2026-12-17T12:00:00Z"}]
    payload["profiles"][0]["facts"] = [{"claim": "Free plan", "source_url": url}]
    payload["comparison_table"][2]["customer"] = {
        "value": "Free plan",
        "source_urls": [url],
        "type": "fact",
    }
    payload["key_differentiators"] = [
        {"point": "Potential fit for small teams", "source_urls": [], "type": "interpretation"}
    ]
    result = render_report(Report.model_validate(payload))
    for output in (result.markdown, result.html):
        for text in (
            "Executive summary",
            "Company profiles",
            "Comparison",
            "Key differentiators",
            "SWOT",
            "Market gaps",
            "Recommendations",
            "Limitations",
            "Sources",
            "AI interpretation",
            "Sourced fact: Free plan",
            "unavailable",
            url,
        ):
            assert text in output
    assert "<table>" in result.html and "[1](" in result.markdown


def test_rendering_escapes_html_and_markdown_from_model_text():
    payload = sample_report()
    payload["executive_summary"] = '<script>alert("x")</script>'
    payload["profiles"][0]["name"] = "A | [click](javascript:bad)"
    payload["recommendations"][0]["action"] = '<img src=x onerror="bad()">'
    result = render_report(Report.model_validate(payload))
    assert "<script>" not in result.html and "<img" not in result.html
    assert "&lt;script&gt;" in result.html and "&lt;img" in result.html
    assert "[click](javascript:" not in result.markdown
    assert r"\|" in result.markdown


def test_renderer_handles_description_only_company_and_unavailable_sources():
    payload = sample_report()
    payload["profiles"][0]["website"] = None
    result = render_report(Report.model_validate(payload))
    assert "Website: unavailable" in result.markdown
    assert "Sourced facts: unavailable" in result.html
