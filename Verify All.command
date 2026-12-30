#!/bin/sh
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then
    .venv/bin/python verify.py full
else
    python3 verify.py full
fi
result=$?
if [ -t 0 ]; then
    printf '\nPress Return to close. '
    read -r answer
fi
exit "$result"
