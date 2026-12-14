#!/usr/bin/env bash
set -euo pipefail
# Kasm owns the desktop lifecycle. Cykick owns only its native child process.
/usr/bin/desktop_ready
if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ]]; then
    exec dbus-run-session -- python3 /usr/local/lib/cykick-kasm/cykick_session.py
fi
exec python3 /usr/local/lib/cykick-kasm/cykick_session.py
