"""Assemble the reviewable n8n workflow from tested Code-node source files."""

import argparse
import json
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "n8n/competitive_analysis.workflow.json"


class Workflow:
    def __init__(self) -> None:
        self.nodes: list[dict[str, Any]] = []
        self.connections: dict[str, Any] = {}

    def add(
        self, name: str, kind: str, parameters: dict[str, Any], version: float, **extra: Any
    ) -> None:
        index = len(self.nodes)
        self.nodes.append(
            {
                "id": str(uuid5(NAMESPACE_URL, "competitor-report/" + name)),
                "name": name,
                "type": "n8n-nodes-base." + kind,
                "typeVersion": version,
                "position": [(index % 8) * 260, (index // 8) * 280],
                "parameters": parameters,
                **extra,
            }
        )

    def code(self, name: str, module: str | None, body: str) -> None:
        source = ""
        if module:
            source = (
                (ROOT / f"n8n/code/{module}.cjs").read_text(encoding="utf-8").split("// Exports")[0]
            )
        # Expected HTTP errors use normal outputs; transform failures reach failure branches.
        wrapped = (
            source
            + "\ntry {\n"
            + body
            + "\n} catch { return [{json: {error_code: 'n8n_failed'}}]; }"
        )
        self.add(name, "code", {"mode": "runOnceForAllItems", "jsCode": wrapped}, 2)

    def branch(self, name: str, expression: str) -> None:
        self.add(
            name,
            "if",
            {
                "conditions": {
                    "options": {
                        "caseSensitive": True,
                        "leftValue": "",
                        "typeValidation": "strict",
                        "version": 2,
                    },
                    "conditions": [
                        {
                            "id": str(uuid5(NAMESPACE_URL, name)),
                            "leftValue": expression,
                            "rightValue": True,
                            "operator": {
                                "type": "boolean",
                                "operation": "true",
                                "singleValue": True,
                            },
                        }
                    ],
                    "combinator": "and",
                },
                "options": {},
            },
            2.2,
        )

    def connect(self, source: str, target: str, output: int = 0) -> None:
        branches = self.connections.setdefault(source, {"main": []})["main"]
        while len(branches) <= output:
            branches.append([])
        branches[output].append({"node": target, "type": "main", "index": 0})

    def http(self, name: str, parameters: dict[str, Any], **extra: Any) -> None:
        self.add(
            name,
            "httpRequest",
            {"authentication": "none", **parameters},
            4.3,
            onError="continueRegularOutput",
            **extra,
        )


def response_options(format: str = "json", timeout: int = 10000) -> dict[str, Any]:
    return {
        "redirect": {"redirect": {"followRedirects": False}},
        "timeout": timeout,
        "response": {
            "response": {
                "fullResponse": True,
                "neverError": True,
                "responseFormat": format,
                "outputPropertyName": "data",
            }
        },
    }


def build_workflow() -> dict[str, Any]:
    flow = Workflow()
    schema = json.loads((ROOT / "n8n/report.schema.json").read_text(encoding="utf-8"))
    schema_js = "const schema = " + json.dumps(schema, separators=(",", ":")) + ";\n"
    flow.add(
        "Research Webhook",
        "webhook",
        {
            "httpMethod": "POST",
            "path": "competitive-analysis",
            "responseMode": "responseNode",
            "options": {},
        },
        2.1,
        webhookId=str(uuid5(NAMESPACE_URL, "competitive-analysis-webhook")),
    )
    flow.code(
        "Validate Input", "input", "return [{json: authenticateInput($input.first().json, $env)}];"
    )
    flow.branch("Authenticated Input", "={{ $json.accepted === true }}")
    flow.add(
        "Reject Request",
        "respondToWebhook",
        {
            "respondWith": "json",
            "responseBody": '{"error":"Invalid workflow request"}',
            "options": {"responseCode": "={{ $json.response_code || 400 }}"},
        },
        1.4,
    )
    flow.add(
        "Accept Request",
        "respondToWebhook",
        {
            "respondWith": "json",
            "responseBody": '{"status":"accepted"}',
            "options": {"responseCode": 202},
        },
        1.4,
    )
    flow.code(
        "Research Domains",
        "input",
        "return researchDomains($('Validate Input').first().json).map(json => ({json}));",
    )
    research_headers = {
        "parameters": [
            {
                "name": "User-Agent",
                "value": "CompetitorReportBot/0.1 (+https://github.com/GloriousPurposeVariant/ai-competitor-report)",
            }
        ]
    }
    robots_options = response_options("text")
    robots_options["batching"] = {"batch": {"batchSize": 1, "batchInterval": 1000}}
    flow.http(
        "Fetch Robots",
        {
            "url": "={{ $json.url }}",
            "sendHeaders": True,
            "headerParameters": research_headers,
            "options": robots_options,
        },
    )
    flow.code(
        "Plan Research",
        "robots",
        "return [{json: planResearch($input.all().map(x => x.json), "
        "$('Research Domains').all().map(x => x.json))}];",
    )
    flow.branch("Allowed Pages", "={{ Array.isArray($json.pages) && $json.pages.length > 0 }}")
    flow.code(
        "Expand Pages", None, "return $('Plan Research').first().json.pages.map(json => ({json}));"
    )
    flow.add(
        "Polite Pause",
        "wait",
        {
            "resume": "timeInterval",
            "amount": "={{ $('Plan Research').first().json.delayMs / 1000 }}",
            "unit": "seconds",
        },
        1.1,
    )
    page_options = response_options("text")
    page_options["batching"] = {
        "batch": {"batchSize": 1, "batchInterval": "={{ $('Plan Research').first().json.delayMs }}"}
    }
    flow.http(
        "Fetch Pages",
        {
            "url": "={{ $json.url }}",
            "sendHeaders": True,
            "headerParameters": research_headers,
            "options": page_options,
        },
    )
    flow.code(
        "Readable Pages",
        "evidence",
        "return [{json: readablePages($input.all().map(x => x.json), "
        "$('Expand Pages').all().map(x => x.json))}];",
    )
    flow.branch("Has Readable Pages", "={{ Array.isArray($json.pages) && $json.pages.length > 0 }}")
    flow.code(
        "Prepare HTML",
        None,
        "return $('Readable Pages').first().json.pages.map(page => ({json: {html: page.html}}));",
    )
    flow.add(
        "Extract Public Text",
        "html",
        {
            "operation": "extractHtmlContent",
            "sourceData": "json",
            "dataPropertyName": "html",
            "extractionValues": {
                "values": [
                    {
                        "key": "title",
                        "cssSelector": "title",
                        "returnValue": "text",
                        "returnArray": False,
                    },
                    {
                        "key": "text",
                        "cssSelector": "body",
                        "returnValue": "text",
                        "returnArray": False,
                        "skipSelectors": "script,style,noscript,nav,footer,header,svg,form",
                    },
                ]
            },
            "options": {"trimValues": True, "cleanUpText": True},
        },
        1.2,
    )
    flow.code(
        "Evidence Bundle",
        "evidence",
        "return [{json: evidenceBundle($input.all().map(x => x.json), "
        "$('Readable Pages').first().json.pages, $('Validate Input').first().json, "
        "[...$('Plan Research').first().json.limitations, "
        "...$('Readable Pages').first().json.limitations])}];",
    )
    flow.branch("Has Evidence", "={{ $json.has_evidence === true }}")
    flow.code(
        "Research Failed",
        None,
        "return [{json: {valid: false, error_code: $json.error_code || 'research_failed'}}];",
    )
    flow.code(
        "Prepare Inference",
        "inference",
        schema_js
        + "return [{json: prepareInference($('Evidence Bundle').first().json, $env, schema)}];",
    )
    flow.branch("Inference Configured", "={{ $json.configured === true }}")

    for suffix, prepared, parsed in [
        ("Initial", "Prepare Inference", "Parse Initial"),
        ("Repair", "Prepare Repair", "Parse Repair"),
    ]:
        flow.branch(f"Use Gemini {suffix}", "={{ $json.provider === 'gemini' }}")
        for provider, header in [("Gemini", "x-goog-api-key"), ("Anthropic", "x-api-key")]:
            headers = [{"name": header, "value": "={{ $env.LLM_API_KEY }}"}]
            if provider == "Anthropic":
                headers.append({"name": "anthropic-version", "value": "2026-10-21"})
            flow.http(
                f"{provider} {suffix}",
                {
                    "method": "POST",
                    "url": "={{ $json.url }}",
                    "sendHeaders": True,
                    "headerParameters": {"parameters": headers},
                    "sendBody": True,
                    "specifyBody": "json",
                    "jsonBody": "={{ $json.request_body }}",
                    "options": response_options(timeout=240000),
                },
            )
            flow.connect(
                f"Use Gemini {suffix}", f"{provider} {suffix}", 0 if provider == "Gemini" else 1
            )
            flow.connect(f"{provider} {suffix}", parsed)
        flow.code(
            parsed,
            "inference",
            schema_js
            + "return [{json: parseProviderResponse($input.first().json, "
            + f"$('{prepared}').first().json.provider, schema)"
            + "}];",
        )
        flow.branch(f"Valid {suffix} Report", "={{ $json.valid === true }}")
        flow.connect(parsed, f"Valid {suffix} Report")
        flow.connect(f"Valid {suffix} Report", "Sign Success")

    flow.branch("Repairable Output", "={{ $json.repairable === true }}")
    flow.code(
        "Prepare Repair",
        "inference",
        schema_js + "return [{json: prepareInference($('Evidence Bundle').first().json, "
        "$env, schema, $('Parse Initial').first().json.report_text)}];",
    )
    flow.branch("Repair Configured", "={{ $json.configured === true }}")
    flow.code(
        "Sign Success",
        "callback",
        "return [{json: signedResult($('Validate Input').first().json, $input.first().json, "
        "$('Evidence Bundle').first().json.sources, $env, $execution.id)}];",
    )
    flow.code(
        "Sign Failure",
        "callback",
        "return [{json: signedResult($('Validate Input').first().json, "
        "{valid: false, error_code: $input.first().json.error_code}, [], $env, $execution.id)}];",
    )
    callback_options = response_options()
    callback_options["response"]["response"]["neverError"] = False
    flow.http(
        "Send Callback",
        {
            "method": "POST",
            "url": "={{ $json.callback_url }}",
            "sendHeaders": True,
            "headerParameters": {
                "parameters": [{"name": "X-N8N-Signature", "value": "={{ $json.signature }}"}]
            },
            "sendBody": True,
            "contentType": "raw",
            "rawContentType": "application/json",
            "body": "={{ $json.callback_body }}",
            "options": callback_options,
        },
        retryOnFail=True,
        maxTries=3,
        waitBetweenTries=1000,
    )

    chain = [
        "Research Webhook",
        "Validate Input",
        "Authenticated Input",
        "Accept Request",
        "Research Domains",
        "Fetch Robots",
        "Plan Research",
        "Allowed Pages",
        "Expand Pages",
        "Polite Pause",
        "Fetch Pages",
        "Readable Pages",
        "Has Readable Pages",
        "Prepare HTML",
        "Extract Public Text",
        "Evidence Bundle",
        "Has Evidence",
        "Prepare Inference",
        "Inference Configured",
        "Use Gemini Initial",
    ]
    for source, target in zip(chain, chain[1:], strict=False):
        flow.connect(source, target)
    flow.connect("Authenticated Input", "Reject Request", 1)
    for name in ["Allowed Pages", "Has Readable Pages", "Has Evidence"]:
        flow.connect(name, "Research Failed", 1)
    flow.connect("Research Failed", "Sign Failure")
    flow.connect("Inference Configured", "Sign Failure", 1)
    flow.connect("Valid Initial Report", "Repairable Output", 1)
    flow.connect("Repairable Output", "Prepare Repair")
    flow.connect("Repairable Output", "Sign Failure", 1)
    flow.connect("Prepare Repair", "Repair Configured")
    flow.connect("Repair Configured", "Use Gemini Repair")
    flow.connect("Repair Configured", "Sign Failure", 1)
    flow.connect("Valid Repair Report", "Sign Failure", 1)
    flow.connect("Sign Success", "Send Callback")
    flow.connect("Sign Failure", "Send Callback")
    return {
        "id": "CompetitivePoC01",
        "name": "Competitive analysis",
        "active": False,
        "nodes": flow.nodes,
        "connections": flow.connections,
        "pinData": {},
        "settings": {
            "executionOrder": "v1",
            "executionTimeout": 600,
            "saveDataErrorExecution": "none",
            "saveDataSuccessExecution": "none",
            "saveExecutionProgress": False,
            "saveManualExecutions": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = json.dumps(build_workflow(), indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != expected:
            print(
                "Workflow export differs from its reviewed source; rebuild or reconcile UI edits."
            )
            return 1
    else:
        TARGET.write_text(expected, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
