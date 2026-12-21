#!/bin/bash
# Default to a local, ad-hoc build. See docs/macos.md for release prerequisites.
set -euo pipefail
cd "$(dirname "$0")/.."
exec "${PYTHON:-python3}" scripts/package_macos.py "$@"
