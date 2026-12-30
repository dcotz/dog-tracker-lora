#!/bin/sh
cd "$(dirname "$0")" || exit 1
python3 scripts/verification/run_tests.py "$@"
result=$?
if [ -t 0 ]; then
    printf '\nPress Return to close. '
    read -r answer
fi
exit "$result"
