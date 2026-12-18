"""Small synthetic reports shared by schema, renderer and callback tests."""

from app.report_schemas import DIMENSIONS


def sample_report():
    return {
        "executive_summary": "AI interpretation: evidence is limited.",
        "profiles": [
            {
                "name": name,
                "website": f"https://{name.lower()}.example.com/",
                "summary": "unavailable",
                "facts": [],
            }
            for name in ("A", "B", "C")
        ],
        "comparison_table": [
            {
                "dimension": dimension,
                **{
                    company: {"value": "unavailable", "source_urls": [], "type": "fact"}
                    for company in ("customer", "competitor_1", "competitor_2")
                },
            }
            for dimension in DIMENSIONS
        ],
        "key_differentiators": [],
        "swot": {"strengths": [], "weaknesses": [], "opportunities": [], "threats": []},
        "market_gaps": [],
        "recommendations": [
            {
                "priority": 1,
                "action": "Collect more public evidence",
                "rationale": "Evidence is limited",
                "expected_impact": "More reliable comparison",
            }
        ],
        "limitations": ["Synthetic fixture; no live research was performed."],
        "sources": [],
    }
