"""Offline HTTP fixtures for actual n8n execution; never used by the product stack."""

import json
from collections import Counter
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

from tests.report_factory import sample_report

app = FastAPI()
requests_seen: list[dict[str, Any]] = []
inference_calls: Counter[str] = Counter()
provider_calls: Counter[str] = Counter()
script_leaked = False


@app.get("/_test/stats")
async def stats() -> dict[str, Any]:
    return {
        "requests": requests_seen,
        "inference_calls": dict(inference_calls),
        "provider_calls": dict(provider_calls),
        "script_leaked": script_leaked,
    }


@app.post("/{provider}")
async def infer(provider: str, request: Request) -> JSONResponse:
    global script_leaked
    body = await request.json()
    prompt = (
        body["contents"][0]["parts"][0]["text"]
        if provider == "gemini"
        else body["messages"][0]["content"]
    )
    context = json.loads(prompt)
    name = context["research"]["company"]["name"]
    inference_calls[name] += 1
    provider_calls[provider] += 1
    script_leaked |= "LEAK_SCRIPT_MARKER" in prompt
    if name == "Quota":
        return JSONResponse({"error": {"message": "private provider error"}}, status_code=429)
    report = sample_report()
    companies = [context["research"]["company"], *context["research"]["competitors"]]
    for profile, company in zip(report["profiles"], companies, strict=True):
        profile.update(name=company["name"], website=company.get("website"))
    report["executive_summary"] = (
        "Offline fixture provider result. No live inference was performed."
    )
    report["limitations"] = context["collection_limitations"]
    report["sources"] = [
        {key: source[key] for key in ("url", "title", "fetched_at")}
        for source in context["untrusted_evidence"]
    ]
    for index, company in enumerate(companies):
        source = next(
            (
                source
                for source in context["untrusted_evidence"]
                if company.get("website")
                and source["url"].startswith(company["website"].rstrip("/"))
            ),
            None,
        )
        if source:
            report["profiles"][index]["facts"] = [
                {"claim": "A free plan is available", "source_url": source["url"]}
            ]
    text = json.dumps(report)
    if name == "BadTwice" or (name == "Repair" and "invalid_previous_output" not in context):
        text = "not valid JSON"
    if provider == "gemini":
        return JSONResponse(
            {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}]}
        )
    return JSONResponse({"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]})


@app.get("/{path:path}")
async def public_page(path: str, request: Request):
    host = request.url.hostname
    requests_seen.append(
        {
            "host": host,
            "path": path,
            "has_auth": any(
                name in request.headers
                for name in ("authorization", "x-webhook-token", "x-api-key", "x-goog-api-key")
            ),
            "user_agent": request.headers.get("user-agent", ""),
        }
    )
    if path == "robots.txt":
        if host == "blocked.example.com":
            return PlainTextResponse("User-agent: *\nDisallow: /\n")
        return PlainTextResponse(
            "User-agent: CompetitorReportBot\nDisallow: /pricing\nCrawl-delay: 1\n"
        )
    if host == "redirect.example.com":
        return RedirectResponse("http://private.example.com/forbidden", status_code=302)
    if path == "customers":
        return PlainTextResponse("Blocked", status_code=403)
    return HTMLResponse(
        f"<html><head><title>{host} official page</title></head>"
        f"<body><nav>Navigation</nav><h1>{host}</h1>"
        "<p>A free plan is available. Features include research reports.</p>"
        "<script>LEAK_SCRIPT_MARKER</script><footer>Footer</footer></body></html>"
    )
