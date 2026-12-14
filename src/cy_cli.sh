#!/usr/bin/env bash
set -euo pipefail
exec python3 /usr/local/lib/cykick-kasm/cykick_session.py --cli "$@"
