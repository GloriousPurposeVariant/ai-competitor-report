from scripts.build_workflow import build_workflow
from scripts.check_n8n_export import inspect


def test_workflow_is_single_reusable_export_without_credentials_or_execution_data():
    workflow = build_workflow()
    assert inspect(workflow) == []
    assert workflow["active"] is False and workflow["pinData"] == {}
    assert sum(node["type"].endswith(".webhook") for node in workflow["nodes"]) == 1
    names = {node["name"] for node in workflow["nodes"]}
    for source, outputs in workflow["connections"].items():
        assert source in names
        for connections in outputs["main"]:
            assert all(item["node"] in names for item in connections)
    assert workflow["settings"]["saveDataErrorExecution"] == "none"


def test_http_nodes_disable_redirects_and_keep_provider_keys_out_of_research():
    nodes = {node["name"]: node for node in build_workflow()["nodes"]}
    for node in nodes.values():
        if node["type"].endswith(".httpRequest"):
            assert node["parameters"]["options"]["redirect"]["redirect"]["followRedirects"] is False
            expected_timeout = 240000 if node["name"].startswith(("Gemini", "Anthropic")) else 10000
            assert node["parameters"]["options"]["timeout"] == expected_timeout
    for name in ("Fetch Robots", "Fetch Pages"):
        headers = nodes[name]["parameters"]["headerParameters"]["parameters"]
        assert [item["name"] for item in headers] == ["User-Agent"]
        assert nodes[name]["parameters"]["options"]["batching"]["batch"]["batchSize"] == 1


def test_workflow_has_no_loop_that_can_repeat_inference():
    workflow = build_workflow()
    visited, active = set(), set()

    def visit(name):
        assert name not in active, "Workflow must not loop into extra inference attempts"
        if name in visited:
            return
        active.add(name)
        for output in workflow["connections"].get(name, {}).get("main", []):
            for connection in output:
                visit(connection["node"])
        active.remove(name)
        visited.add(name)

    visit("Research Webhook")
    assert visited == {node["name"] for node in workflow["nodes"]}
    providers = [
        node
        for node in workflow["nodes"]
        if node["name"]
        in ("Gemini Initial", "Anthropic Initial", "Gemini Repair", "Anthropic Repair")
    ]
    assert len(providers) == 4 and all(not node.get("retryOnFail") for node in providers)
    callback = next(node for node in workflow["nodes"] if node["name"] == "Send Callback")
    assert callback["retryOnFail"] and callback["parameters"]["contentType"] == "raw"
