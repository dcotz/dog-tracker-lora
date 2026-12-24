#!/bin/sh
[ "$(git symbolic-ref -q HEAD)" = refs/heads/main ] || exit 0
git show-ref --verify --quiet refs/remotes/origin/main || exit 0

# Only prune merged branches with a missing, same-name upstream on origin.
git for-each-ref --merged=refs/remotes/origin/main \
    --format='%(refname:lstrip=2) %(upstream) %(worktreepath)' refs/heads |
while read -r branch upstream worktree; do
    [ -z "$worktree" ] && [ "$branch" != main ] || continue
    [ "$upstream" = "refs/remotes/origin/$branch" ] || continue
    git show-ref --verify --quiet "$upstream"
    [ "$?" = 1 ] || continue
    git branch -d -- "$branch"
done
exit 0
