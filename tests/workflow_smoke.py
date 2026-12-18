"""Exercise actual n8n nodes against offline pages/provider fixtures in Docker."""

import argparse
import asyncio
from uuid import uuid4

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings
from app.db import create_engine
from app.models import Customer
from app.security import generate_api_key, hash_api_key


async def main(quick: bool, expected_provider: str) -> None:
    settings = Settings()
    assert settings.api_key_pepper is not None
    engine = create_engine(settings)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    owners = [uuid4(), uuid4()]
    keys = [generate_api_key(owner) for owner in owners]
    async with factory.begin() as session:
        for index, owner in enumerate(owners):
            session.add(
                Customer(
                    id=owner,
                    name=f"Workflow fixture {index}",
                    api_key_hash=hash_api_key(keys[index], settings.api_key_pepper),
                )
            )
    try:
        async with httpx.AsyncClient(base_url="http://api:8000", timeout=15) as client:
            for _ in range(30):
                unauthenticated = await client.post(
                    "http://n8n:5678/webhook/competitive-analysis", json={}
                )
                if unauthenticated.status_code != 404:
                    break
                await asyncio.sleep(1)
            assert unauthenticated.status_code == 401, "Workflow must reject unsigned dispatch"
            headers = [{"Authorization": "Bearer " + key} for key in keys]
            initial_stats = (await client.get("http://workflow-fixture/_test/stats")).json()
            scenarios = [("Customer A", 0, None, "completed", None)]
            if not quick:
                scenarios += [
                    ("Customer B", 1, None, "completed", None),
                    ("Repair", 0, None, "completed", None),
                    ("Quota", 0, None, "failed", "llm_error"),
                    ("BadTwice", 0, None, "failed", "invalid_report"),
                    ("Blocked", 0, "blocked.example.com", "failed", "research_failed"),
                    ("Private", 0, "private.example.com", "failed", "research_failed"),
                    ("Redirect", 0, "redirect.example.com", "failed", "research_failed"),
                ]
            for name, owner_index, host, expected_status, expected_error in scenarios:
                body = {
                    "company": {"name": name, "website": f"http://{host or 'a.example.com'}/"},
                    "competitors": [
                        {"name": "B", "website": f"http://{host or 'b.example.com'}/"},
                        {"name": "C", "website": f"http://{host or 'c.example.com'}/"},
                    ],
                    "priorities": ["pricing"],
                    "recipient_email": "reader@example.com",
                }
                created = await client.post("/analyses", json=body, headers=headers[owner_index])
                assert created.status_code == 202
                path = "/analyses/" + created.json()["analysis_id"]
                for _ in range(120):
                    detail = (await client.get(path, headers=headers[owner_index])).json()
                    if detail["status"] in {"completed", "failed"}:
                        break
                    await asyncio.sleep(1)
                assert detail["status"] == expected_status, (
                    f"{name}: {detail['status']} / {detail.get('error_code')}"
                )
                assert detail["error_code"] == expected_error
                assert detail["delivery_status"] == "not_requested"
                assert (await client.get(path, headers=headers[1 - owner_index])).status_code == 404
                if expected_status == "completed":
                    assert detail["report_json"]["profiles"][0]["name"] == name
                    assert detail["report_json"]["profiles"][0]["facts"]
                    assert detail["report_json"]["sources"]
                    for format in ("json", "markdown", "html"):
                        assert (
                            await client.get(
                                path + "/report",
                                params={"format": format},
                                headers=headers[owner_index],
                            )
                        ).status_code == 200
                        assert (
                            await client.get(
                                path + "/report",
                                params={"format": format},
                                headers=headers[1 - owner_index],
                            )
                        ).status_code == 404
                print(
                    f"{name}: {expected_status}"
                    + (f" ({expected_error})" if expected_error else ""),
                    flush=True,
                )
            stats = (await client.get("http://workflow-fixture/_test/stats")).json()
            for provider in ("gemini", "anthropic"):
                delta = stats["provider_calls"].get(provider, 0) - initial_stats[
                    "provider_calls"
                ].get(provider, 0)
                assert (delta > 0) if provider == expected_provider else (delta == 0)
            assert not stats["script_leaked"]
            assert all(
                not item["has_auth"] and item["user_agent"].startswith("CompetitorReportBot/")
                for item in stats["requests"]
            )
            assert all(
                item["path"] != "pricing" and item["host"] != "private.example.com"
                for item in stats["requests"]
            )
            if not quick:
                for name, count in {
                    "Customer B": 1,
                    "Repair": 2,
                    "Quota": 1,
                    "BadTwice": 2,
                }.items():
                    assert (
                        stats["inference_calls"][name]
                        - initial_stats["inference_calls"].get(name, 0)
                        == count
                    )
            print(
                "Offline n8n runtime checks passed; no live inference or email was performed.",
                flush=True,
            )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--provider", choices=("gemini", "anthropic"), default="gemini")
    args = parser.parse_args()
    asyncio.run(main(args.quick, args.provider))
