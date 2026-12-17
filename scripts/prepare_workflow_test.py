"""Prepare an ignored offline test copy; never import it into a real n8n instance."""

import json
import secrets
from pathlib import Path

from scripts.build_workflow import build_workflow


def main() -> None:
    workflow = build_workflow()
    for node in workflow["nodes"]:
        if node["name"] in {
            "Gemini Initial",
            "Gemini Repair",
            "Anthropic Initial",
            "Anthropic Repair",
        }:
            provider = node["name"].split()[0].lower()
            node["parameters"]["url"] = "http://workflow-fixture/" + provider
    # Disposable test databases may retain synthetic results for local diagnosis.
    workflow["settings"]["saveDataErrorExecution"] = "all"
    workflow["settings"]["saveDataSuccessExecution"] = "all"
    directory = Path(".tmp/workflow-runtime")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "offline.workflow.json").write_text(
        json.dumps(workflow, indent=2) + "\n", encoding="utf-8"
    )
    environment = Path(".tmp/workflow-test.env")
    if not environment.exists():
        names = (
            "POSTGRES_PASSWORD",
            "APP_DB_PASSWORD",
            "N8N_DB_PASSWORD",
            "N8N_ENCRYPTION_KEY",
            "API_KEY_PEPPER",
            "N8N_WEBHOOK_TOKEN",
            "N8N_CALLBACK_SECRET",
            "WORKFLOW_TEST_API_KEY",
        )
        with environment.open("x", encoding="utf-8") as output:
            output.write("\n".join(name + "=" + secrets.token_urlsafe(32) for name in names))
            output.write("\nAPI_PORT=18003\nN8N_PORT=15681\n")
    print("Prepared offline workflow copy; provider URLs point only to workflow-fixture.")


if __name__ == "__main__":
    main()
