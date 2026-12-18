import json
from uuid import uuid4

import pytest

from app.analysis_schemas import AnalysisInput
from scripts.demo_http import DemoError
from scripts.demo_runner import DemoCustomer, RunState, execute


class FakeAPI:
    def __init__(self, owner=None):
        self.owner = owner or uuid4()
        self.analysis = uuid4()
        self.calls = []
        self.history = []
        self.uncertain = False
        self.foreign_status = 404
        self.analysis_status = "completed"

    def json(self, method, path, body=None, expected=200):
        self.calls.append((method, path))
        if path == "/me":
            return {"id": str(self.owner)}
        if path == "/analyses":
            if self.uncertain:
                raise DemoError("Uncertain result")
            return {"analysis_id": str(self.analysis), "status": "queued"}
        if path.endswith("/deliveries"):
            if method == "POST":
                self.history = [self.delivery()]
                if self.uncertain:
                    self.history = []
                    raise DemoError("Uncertain result")
                return {"delivery_id": str(uuid4()), "status": "queued"}
            return self.history
        return {
            "analysis_id": str(self.analysis),
            "status": self.analysis_status,
            "created_at": "2026-01-01T00:00:00Z",
            "started_at": None,
            "finished_at": None,
            "error_code": "n8n_timeout" if self.analysis_status == "failed" else None,
            "error_message": None,
            "delivery_status": "not_requested",
        }

    def request(self, method, path, body=None):
        self.calls.append((method, path))
        if str(self.analysis) not in path:
            return self.foreign_status, b"{}"
        return 200, b"synthetic report"

    def delivery(self, status="sent"):
        return {
            "id": str(uuid4()),
            "analysis_id": str(self.analysis),
            "connection_id": str(uuid4()),
            "sender_email": "sender@example.com",
            "recipient_email": "recipient@example.com",
            "status": status,
            "provider_message_id": "synthetic-message" if status == "sent" else None,
            "error_code": "email_delivery_unknown" if status == "failed" else None,
            "error_message": None,
            "created_at": "2026-01-01T00:00:00Z",
            "started_at": None,
            "finished_at": None,
            "sent_at": None,
        }


@pytest.fixture
def demo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    research = AnalysisInput.model_validate(
        {
            "company": {"name": "Demo", "description": "Synthetic research"},
            "competitors": [
                {"name": "First", "website": "https://first.example.com"},
                {"name": "Second", "website": "https://second.example.com"},
            ],
            "recipient_email": "recipient@example.com",
        }
    )
    customers = [DemoCustomer(label, FakeAPI(), research) for label in ["a", "b"]]
    return customers, tmp_path / ".tmp" / "demo"


def test_ab_run_then_delivery_resume_does_not_repeat_posts(demo, capsys):
    customers, directory = demo
    execute(customers, directory, interval=0)
    for customer in customers:
        assert customer.client.calls.count(("POST", "/analyses")) == 1
        assert not customer.client.history
        for extension in ["json", "md", "html"]:
            assert (directory / f"{customer.label}-report.{extension}").exists()
    state = RunState.model_validate_json((directory / "state.json").read_text())
    assert len(state.customers) == 2
    for _ in range(2):
        execute(customers, directory, resume=True, send_email=True, interval=0)
    for customer in customers:
        assert customer.client.calls.count(("POST", "/analyses")) == 1
        assert (
            customer.client.calls.count(
                ("POST", f"/analyses/{customer.client.analysis}/deliveries")
            )
            == 1
        )
        assert (directory / f"{customer.label}-delivery.json").exists()
    assert "A/B isolation" in capsys.readouterr().out


def test_same_customer_keys_fail_before_creating_analyses(demo):
    customers, directory = demo
    customers[1].client.owner = customers[0].client.owner
    with pytest.raises(DemoError, match="two different"):
        execute(customers, directory)
    assert not directory.exists()
    assert all(c.client.calls == [("GET", "/me")] for c in customers)


@pytest.mark.parametrize("operation", ["analysis", "delivery"])
def test_lost_post_response_is_never_replayed_on_resume(demo, operation):
    customers, directory = demo
    customers = customers[:1]
    client = customers[0].client
    if operation == "delivery":
        execute(customers, directory, interval=0)
    client.uncertain = True
    with pytest.raises(DemoError, match="Uncertain result"):
        execute(
            customers,
            directory,
            resume=operation == "delivery",
            send_email=operation == "delivery",
            interval=0,
        )
    post_count = sum(method == "POST" for method, _ in client.calls)
    with pytest.raises(DemoError, match="uncertain outcome"):
        execute(customers, directory, resume=True, send_email=True, interval=0)
    assert sum(method == "POST" for method, _ in client.calls) == post_count


def test_isolation_failure_prevents_email(demo):
    customers, directory = demo
    customers[0].client.foreign_status = 200
    with pytest.raises(DemoError, match="isolation check failed"):
        execute(customers, directory, send_email=True, interval=0)
    assert all(not c.client.history for c in customers)


def test_failed_delivery_stays_failed_without_resend(demo):
    customers, directory = demo
    customers = customers[:1]
    client = customers[0].client
    client.history = [client.delivery("failed")]
    with pytest.raises(DemoError, match="email_delivery_unknown"):
        execute(customers, directory, send_email=True, interval=0)
    assert ("POST", f"/analyses/{client.analysis}/deliveries") not in client.calls
    assert json.loads((directory / "a-delivery.json").read_text())["status"] == "failed"


def test_resume_checks_customer_identity(demo):
    customers, directory = demo
    execute(customers, directory, interval=0)
    customers[0].client.owner = uuid4()
    with pytest.raises(DemoError, match="same customer"):
        execute(customers, directory, resume=True, interval=0)


def test_run_directory_must_be_private_and_new(demo):
    customers, directory = demo
    with pytest.raises(DemoError, match="ignored .tmp"):
        execute(customers, directory.parents[1] / "tracked")
    execute(customers, directory, interval=0)
    with pytest.raises(DemoError, match="already exists"):
        execute(customers, directory, interval=0)


def test_failed_analysis_never_downloads_or_sends(demo):
    customers, directory = demo
    customers[0].client.analysis_status = "failed"
    with pytest.raises(DemoError, match="n8n_timeout"):
        execute(customers, directory, send_email=True, interval=0)
    assert not list(directory.glob("*-report.*"))
    assert all(not c.client.history for c in customers)
