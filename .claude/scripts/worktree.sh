#!/usr/bin/env bash
# One worktree per PR, shared by the agents that build, review and document it (ADR 0014).
#   worktree.sh new <branch>   create or reuse the branch's worktree and print its path; a new branch starts at origin/main
#   worktree.sh list           show the worktrees
#   worktree.sh clean          remove worktrees whose branch is merged into main and has no local changes
set -euo pipefail

die() { echo "worktree.sh: $*" >&2; exit 1; }

# The main checkout, also when called from inside a worktree.
root="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"
trees="$root/.claude/worktrees"

# Two agents can start at once, and parallel fetches fight over ref locks.
fetch() {
  local try
  for try in 1 2 3 4 5; do
    git -C "$root" fetch -q --prune origin 2>/dev/null && return 0
    sleep "$try"
  done
  die "git fetch failed: check the network and the GitHub login"
}

new() {
  local branch="${1:-}" path
  [[ "$branch" =~ ^(phase|chore|docs)/[a-z0-9][a-z0-9./-]*$ && "$branch" != *..* ]] \
    || die "branch must look like phase/p5/store or chore/fix-ci (got '$branch')"
  path="$trees/${branch//\//-}"
  if [[ -e "$path/.git" ]]; then
    [[ "$(git -C "$path" branch --show-current)" == "$branch" ]] || die "$path holds another branch"
    echo "$path"
    return
  fi
  fetch
  if git -C "$root" show-ref -q --verify "refs/heads/$branch"; then
    git -C "$root" worktree add -q "$path" "$branch" >&2
  elif git -C "$root" show-ref -q --verify "refs/remotes/origin/$branch"; then
    git -C "$root" worktree add -q --track -b "$branch" "$path" "origin/$branch" >&2
  else
    git -C "$root" worktree add -q --no-track -b "$branch" "$path" origin/main >&2
  fi
  echo "$path"
}

# PRs land as merge commits, so a merged branch is inside main but not on its first-parent line. A new branch that has
# no commits yet points at a commit that is on that line.
merged() {
  local tip
  tip="$(git -C "$root" rev-parse "$1")"
  git -C "$root" merge-base --is-ancestor "$tip" origin/main \
    && ! git -C "$root" rev-list --first-parent origin/main | grep -qx "$tip"
}

clean() {
  local path branch
  fetch
  for path in "$trees"/*/; do
    [[ -e "$path/.git" ]] || continue
    path="${path%/}"
    branch="$(git -C "$path" branch --show-current)"
    if [[ -z "$branch" ]] || ! merged "$branch"; then
      echo "kept    ${branch:-$path} (not merged)"
    elif git -C "$root" worktree remove "$path" 2>/dev/null; then
      git -C "$root" branch -q -D "$branch"
      echo "removed $branch"
    else
      echo "kept    $branch (local changes)"
    fi
  done
}

case "${1:-}" in
  new) new "${2:-}" ;;
  list) git -C "$root" worktree list ;;
  clean) clean ;;
  *) die "usage: worktree.sh new <branch> | list | clean" ;;
esac
