#!/bin/zsh
set -eu
umask 077
cd "${0:A:h}/../.."
export PATH="$HOME/Library/Android/sdk/platform-tools:/usr/local/bin:/opt/homebrew/bin:/usr/sbin:$PATH"
# Use the same path as Start Dashboard.command. Resolve an environment directory
# alias only, never the Python symlink (that would bypass the virtual environment).
interpreter="${HIL_PYTHON:-}"
if [[ -z "$interpreter" && -x .web-env/bin/python ]]; then
    interpreter="$(cd .web-env && pwd -P)/bin/python"
fi
if [[ -z "$interpreter" ]]; then
    echo "Missing .web-env. See tests/hardware/README.md or set HIL_PYTHON to the bench Python."
    exit 2
fi
echo "Hardware tests • $interpreter"
exec "$interpreter" -B tests/hardware/dashboard.py
