#!/bin/zsh
set -eu
umask 077
cd "${0:A:h}/../.."
export PATH="$HOME/Library/Android/sdk/platform-tools:/usr/local/bin:/opt/homebrew/bin:/usr/sbin:$PATH"
exec "${HIL_PYTHON:-python3.12}" -B tests/hardware/dashboard.py
