#!/usr/bin/env bash
set -euo pipefail
# Run inside the Compose development container; curl is provided by its image.
cd "$(dirname "$0")/.."
exec python -m scripts.demo "$@"
