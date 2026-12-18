"""Resumable report walkthrough; credentials are never written to run state."""

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.analysis_schemas import AnalysisAccepted, AnalysisDetail, AnalysisInput
from app.delivery_schemas import DeliveryDetail
from scripts.demo_http import CurlClient, DemoError, safe_code


class CustomerState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_id: UUID
    analysis_id: UUID | None = None
    analysis_requested: bool = False
    delivery_requested: bool = False


class RunState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customers: dict[Literal["a", "b"], CustomerState]


@dataclass
class DemoCustomer:
    label: Literal["a", "b"]
    client: CurlClient
    research: AnalysisInput | None = None


def save_state(directory: Path, state: RunState) -> None:
    temporary = directory / "state.pending.json"
    temporary.write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
    temporary.replace(directory / "state.json")


def prepare_state(directory: Path, customers: list[DemoCustomer], resume: bool) -> RunState:
    if not directory.resolve().is_relative_to((Path.cwd() / ".tmp").resolve()):
        raise DemoError("Use a run directory inside the ignored .tmp folder.")
    owners = {
        customer.label: UUID(customer.client.json("GET", "/me")["id"]) for customer in customers
    }
    if len(set(owners.values())) != len(owners):
        raise DemoError("A/B demonstration needs two different application customers.")
    if resume:
        state = RunState.model_validate_json((directory / "state.json").read_text(encoding="utf-8"))
        if set(state.customers) != set(owners) or any(
            state.customers[label].owner_id != owner for label, owner in owners.items()
        ):
            raise DemoError("Resume with the same customer files used for this run.")
        return state
    if directory.exists():
        raise DemoError("Run directory already exists. Use --resume or choose a new directory.")
    if any(customer.research is None for customer in customers):
        raise DemoError("A new run requires a JSON research input for each customer.")
    directory.mkdir(parents=True, mode=0o700)
    state = RunState(
        customers={label: CustomerState(owner_id=owner) for label, owner in owners.items()}
    )
    save_state(directory, state)
    return state


def generate_report(
    customer: DemoCustomer, directory: Path, state: RunState, timeout: int, interval: float
) -> UUID:
    saved = state.customers[customer.label]
    prefix = customer.label.upper()
    if saved.analysis_id is None:
        if saved.analysis_requested:
            raise DemoError(
                "Previous analysis request had an uncertain outcome. "
                "Inspect API logs before creating another run."
            )
        if customer.research is None:
            raise DemoError(
                "This customer has not started. Supply its original input JSON to resume."
            )
        saved.analysis_requested = True
        save_state(directory, state)
        accepted = AnalysisAccepted.model_validate(
            customer.client.json(
                "POST", "/analyses", customer.research.model_dump(mode="json"), expected=202
            )
        )
        saved.analysis_id = accepted.analysis_id
        save_state(directory, state)
    analysis_id = saved.analysis_id
    print(f"{prefix}: analysis {analysis_id}", flush=True)
    deadline, previous = time.monotonic() + timeout, None
    while time.monotonic() < deadline:
        detail = AnalysisDetail.model_validate(
            customer.client.json("GET", f"/analyses/{analysis_id}")
        )
        if detail.status != previous:
            print(f"{prefix}: analysis {detail.status}", flush=True)
            previous = detail.status
        if detail.status == "failed":
            raise DemoError(f"{prefix}: analysis failed ({safe_code(detail.error_code)}).")
        if detail.status == "completed":
            for format_name, extension in [("json", "json"), ("markdown", "md"), ("html", "html")]:
                status, content = customer.client.request(
                    "GET", f"/analyses/{analysis_id}/report?format={format_name}"
                )
                if status != 200:
                    raise DemoError(f"{prefix}: could not download the report (HTTP {status}).")
                (directory / f"{customer.label}-report.{extension}").write_bytes(content)
            print(f"{prefix}: report formats saved", flush=True)
            return analysis_id
        time.sleep(interval)
    raise DemoError(
        f"{prefix}: polling deadline reached. Resume this run to check the existing analysis."
    )


def verify_isolation(customers: list[DemoCustomer], state: RunState) -> None:
    if len(customers) != 2:
        print("Single-customer run; A/B isolation check requires both customers.", flush=True)
        return
    for customer, other in [(customers[0], customers[1]), (customers[1], customers[0])]:
        identifier = state.customers[other.label].analysis_id
        for suffix in [
            "",
            "/report?format=json",
            "/report?format=markdown",
            "/report?format=html",
            "/deliveries",
        ]:
            status, _ = customer.client.request("GET", f"/analyses/{identifier}{suffix}")
            if status != 404:
                raise DemoError(
                    "Cross-customer isolation check failed. Email delivery was not started."
                )
    print(
        "A/B isolation: both customers receive 404 for the other customer's resources.", flush=True
    )


def deliver_report(
    customer: DemoCustomer, directory: Path, state: RunState, timeout: int, interval: float
) -> None:
    saved = state.customers[customer.label]
    path = f"/analyses/{saved.analysis_id}/deliveries"
    history = customer.client.json("GET", path)
    if not isinstance(history, list):
        raise DemoError("Invalid delivery history response.")
    if not history:
        if saved.delivery_requested:
            raise DemoError(
                "Previous delivery request had an uncertain outcome. "
                "Inspect delivery history; no automatic resend."
            )
        saved.delivery_requested = True
        save_state(directory, state)
        customer.client.json("POST", path, expected=202)
    deadline, previous = time.monotonic() + timeout, None
    while time.monotonic() < deadline:
        history = customer.client.json("GET", path)
        if not isinstance(history, list) or not history:
            raise DemoError("Delivery history is unavailable. No automatic resend was made.")
        delivery = DeliveryDetail.model_validate(history[0])
        if delivery.status != previous:
            print(f"{customer.label.upper()}: delivery {delivery.status}", flush=True)
            previous = delivery.status
        (directory / f"{customer.label}-delivery.json").write_text(
            delivery.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        if delivery.status == "failed":
            raise DemoError(
                f"Delivery failed ({safe_code(delivery.error_code)}). "
                "Inspect its saved metadata before retrying manually."
            )
        if delivery.status == "sent":
            if not delivery.provider_message_id:
                raise DemoError("The provider message ID is missing.")
            print(
                f"{customer.label.upper()}: provider accepted the message; "
                "verify the recipient inbox.",
                flush=True,
            )
            return
        time.sleep(interval)
    raise DemoError(
        "Delivery polling timed out. Resume to inspect existing delivery; do not resend blindly."
    )


def execute(
    customers: list[DemoCustomer],
    directory: Path,
    *,
    resume: bool = False,
    send_email: bool = False,
    timeout: int = 900,
    interval: float = 2,
) -> None:
    state = prepare_state(directory, customers, resume)
    for customer in customers:
        generate_report(customer, directory, state, timeout, interval)
    verify_isolation(customers, state)
    if send_email:
        for customer in customers:
            deliver_report(customer, directory, state, min(timeout, 360), interval)
    else:
        print(
            "Reports ready. Email delivery was not requested; "
            "use --resume --send-email after review.",
            flush=True,
        )
