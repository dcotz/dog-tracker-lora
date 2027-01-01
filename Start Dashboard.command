#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ -n "${VIRTUAL_ENV:-}" ] && [ -x "$VIRTUAL_ENV/bin/python" ]; then
    "$VIRTUAL_ENV/bin/python" -m backend.tracking_service --trusted-lan && exit 0
fi
for python_path in venv/bin/python .venv/bin/python env/bin/python .env/bin/python .dev-env/bin/python; do
    if [ -x "$python_path" ]; then
        "$python_path" -m backend.tracking_service --trusted-lan && exit 0
    fi
done
if command -v python3 >/dev/null 2>&1; then
    python3 -m backend.tracking_service --trusted-lan && exit 0
fi
echo "Complete First launch in backend/tracking_service/README.md to create a Python virtual environment."
printf 'Press Return to close.'
read -r answer
