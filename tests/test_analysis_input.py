from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.analysis_schemas import AnalysisInput


def sample_input() -> dict:
    return {
        "company": {"name": "Customer product", "website": "https://example.com"},
        "competitors": [
            {"name": "One", "website": "https://example.org"},
            {"name": "Two", "website": "https://example.net"},
        ],
        "priorities": ["pricing", "features"],
        "recipient_email": "recipient@example.com",
    }


def test_description_only_and_ignored_identity_fields() -> None:
    payload = sample_input()
    payload["company"] = {"name": " Product ", "description": "Short description"}
    payload["customer_id"] = "unverified"
    payload["callback_url"] = "https://attacker.example.com"
    result = AnalysisInput.model_validate(payload)
    assert result.company.name == "Product"
    assert result.company.website is None
    assert "customer_id" not in result.model_dump()
    assert "callback_url" not in result.model_dump()


@pytest.mark.parametrize("count", [0, 1, 3])
def test_exactly_two_competitors(count: int) -> None:
    payload = sample_input()
    payload["competitors"] = [payload["competitors"][0]] * count
    with pytest.raises(ValidationError):
        AnalysisInput.model_validate(payload)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com",
        "https://user:password@example.com",
        "http://127.0.0.1",
        "http://[::1]",
        "http://10.0.0.1",
        "http://localhost",
        "http://site.internal",
        "http://service.localhost",
        "http://169.254.169.254",
    ],
)
def test_rejects_nonpublic_or_credentialed_urls(url: str) -> None:
    payload = sample_input()
    payload["competitors"][0]["website"] = url
    with pytest.raises(ValidationError):
        AnalysisInput.model_validate(payload)


@pytest.mark.parametrize(
    "field,value",
    [
        ("company", {"name": "No context"}),
        ("company", {"name": " ", "description": "Text"}),
        ("company", {"name": "Bad\x00name", "description": "Text"}),
        ("company", {"name": "Name", "description": "Bad\ud800text"}),
        ("recipient_email", "not-an-email"),
        ("priorities", ["unsupported"]),
    ],
)
def test_invalid_analysis_input(field: str, value: object) -> None:
    payload = deepcopy(sample_input())
    payload[field] = value
    with pytest.raises(ValidationError):
        AnalysisInput.model_validate(payload)


def test_public_ip_is_valid_syntax() -> None:
    payload = sample_input()
    payload["company"]["website"] = "https://1.1.1.1"
    assert AnalysisInput.model_validate(payload).company.website is not None
