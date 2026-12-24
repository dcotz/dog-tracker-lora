#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if git config --get core.hooksPath >/dev/null; then
    echo "Custom core.hooksPath detected. Integrate .githooks manually." >&2
    exit 1
fi

hooks=$(git rev-parse --git-common-dir)/hooks
mkdir -p "$hooks"
files="cleanup-branches.sh post-checkout post-merge"
for file in $files; do
    target="$hooks/$file"
    if [ -L "$target" ] || { [ -e "$target" ] && ! cmp -s ".githooks/$file" "$target"; }; then
        echo "Existing $target differs. Back it up and move it aside before installing." >&2
        exit 1
    fi
done

for file in $files; do
    install -m 755 ".githooks/$file" "$hooks/$file"
done
git config --local remote.origin.prune true
echo "Installed branch cleanup hooks and enabled pruning for origin."
