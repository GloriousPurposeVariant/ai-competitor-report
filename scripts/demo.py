"""Docker entry point for the curl-based single-customer or A/B demonstration."""

import argparse
import sys
from pathlib import Path
from typing import Literal

from app.analysis_schemas import AnalysisInput
from scripts.demo_http import CurlClient, DemoError, DemoSettings
from scripts.demo_runner import DemoCustomer, execute


def timeout_seconds(value: str) -> int:
    parsed = int(value)
    if not 1 <= parsed <= 1800:
        raise argparse.ArgumentTypeError("Use a polling timeout between 1 and 1800 seconds")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--customer-a",
        type=Path,
        required=True,
        help="Private env file containing CUSTOMER_API_KEY",
    )
    parser.add_argument("--customer-b", type=Path, help="Optional second customer env file")
    parser.add_argument("--input-a", type=Path, help="Research request JSON for A")
    parser.add_argument("--input-b", type=Path, help="Research request JSON for B")
    parser.add_argument("--run-dir", type=Path, default=Path(".tmp/demo"))
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reuse saved analysis IDs; do not start a new analysis",
    )
    parser.add_argument(
        "--send-email", action="store_true", help="Send completed reports to their saved recipients"
    )
    parser.add_argument("--timeout", type=timeout_seconds, default=900)
    args = parser.parse_args()
    if args.input_b and not args.customer_b:
        parser.error("--input-b requires --customer-b")
    try:
        customers = []
        choices: list[tuple[Literal["a", "b"], Path | None, Path | None]] = [
            ("a", args.customer_a, args.input_a),
            ("b", args.customer_b, args.input_b),
        ]
        for label, environment, input_path in choices:
            if environment is None:
                continue
            if not environment.is_file():
                raise DemoError("A customer environment file is missing.")
            settings = DemoSettings(_env_file=environment)
            research = (
                AnalysisInput.model_validate_json(input_path.read_text(encoding="utf-8-sig"))
                if input_path
                else None
            )
            customers.append(DemoCustomer(label, CurlClient(settings), research))
        execute(
            customers,
            args.run_dir,
            resume=args.resume,
            send_email=args.send_email,
            timeout=args.timeout,
        )
    except DemoError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (ValueError, OSError, KeyError, TypeError):
        print(
            "Check private customer files, input JSON and saved run state. "
            "No private values displayed.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
