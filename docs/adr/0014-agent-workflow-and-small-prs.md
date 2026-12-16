# ADR 0014 — Phases are delivered as small PRs by a fixed agent workflow

- **Status:** Accepted
- **Date:** 2026-12-16
- **Supersedes:** the branch lifecycle of [ADR 0009](0009-repository-layout-and-branches.md) (its repository layout stays)
- **Relates to:** [ADR 0007](0007-zero-cost-policy.md), [ADR 0012](0012-gitops-bootstrap.md)

## Context
One branch and one PR per phase made PRs too big to review: P1 changed about 4,700 lines in one PR. Most rework came from
provider limits that were found only at apply time, such as a ruleset bypass that GitHub refuses on a personal account.
Claude writes most of the code, so the order of work, the checks and the limits on what agents may do should be in the
repository, the same on every computer.

## Decision
- **Small PRs.** A phase is split into PRs with one purpose each, about 400 changed lines without lock files.
  - Branch `phase/pN/<slug>` from `main`, in its own worktree under `.claude/worktrees/`.
  - A PR that needs another waits for its merge; there are no stacked PRs. At most two are built at once, with no shared files.
  - Merge commits stay. The tag `pN-<slug>` goes on the merge of the phase's last PR.
- **`main` stays deployable.** Argo CD syncs it, so unfinished parts stay disabled in `deploy/envs/oci`.
- **Three saved workflows** in `.claude/workflows/`: plan, build, close. A workflow can't ask questions while it runs, so
  each one ends where the owner decides: at a draft PR.
- **Seven agents** in `.claude/agents/`, each with its own context, model and thinking level:

  | Agent | Model | Effort |
  |---|---|---|
  | researcher | Sonnet | high |
  | planner | Opus | xhigh |
  | app-builder | Opus | medium |
  | platform-builder | Opus | high |
  | reviewer | Opus | high |
  | docs | Sonnet | medium |
  | closer | Sonnet | high |

- **The owner merges, applies and logs in.** A hook (`.claude/hooks/guard.py`) blocks agents from applying, destroying,
  merging, pushing to `main` or reading credentials. In the owner's own conversation, live changes need a confirmation.

## Consequences
- Each PR can be read in one sitting, and a problem is reverted without undoing the phase.
- The owner merges more PRs per phase.
- No second agent reviews the plan. The owner's approval of the plan PR is its only independent check.
- The hook reads commands, not programs. A script that an agent writes and runs isn't inspected, so the `main` ruleset
  and keeping credentials away from agents remain the real boundary.
- The workflows need Claude Code with dynamic workflows, and they use more tokens than one conversation.
