# Agent workflow

How to take a phase from the roadmap to done with the agents. The decision is in [ADR 0014](../adr/0014-agent-workflow-and-small-prs.md).

## Before the first run
- Use a computer with the development tools: `git`, `uv`, `make`, `gh` (logged in), plus `tofu`, `helm` and `kubeconform` for
  platform PRs (`make tools-admin`). On Windows, that means WSL.
- Run `make sync` and `uv run pre-commit install`.
- Start Claude Code in the repository's main checkout, with `main` up to date. On a Pro plan, turn dynamic workflows on in
  `/config`.

## 1. Plan
```text
/phase-plan p5
```
Ends with a draft PR that adds `docs/phases/p5-plan.md`: the PRs, the checks, your steps, and the decisions you need to make.
**Read this one carefully: no other agent checks the plan.** Ask for changes in the same conversation. Merging the PR
approves the plan.

## 2. Build
```text
/phase-build the migrations and store PRs of p5
```
Claude reads those entries from the plan on `main` and starts the run. At most two PRs run at once, and only if neither needs the
other and they share no files. Each PR goes through build, review, up to two rounds of fixes, and docs. It ends as one of:

| Status | What to do |
|---|---|
| `ready to merge` | read it, mark it ready and merge, then run its "Your steps" |
| `needs owner` | a finding is still open, or CI isn't green: the reason is at the top of the PR |
| `blocked` | the plan is wrong, a tool is missing, or a live resource would be replaced: decide, then run it again |
| `failed` | an agent stopped: run it again, the worktree keeps the work |

To review and document code that is already on a branch, ask for that: the entry gets `branch` and `built: true`.

## 3. Close
After the last PR is merged and applied:
```bash
mkdir -p .cache && make verify-p5 2>&1 | tee .cache/verify-p5.log
```
```text
/phase-close p5
```
If anything is unproven, you get the list and nothing is written. Otherwise you get a draft PR with the overview and the
roadmap status. Merge it, and tag the merge:
```bash
git tag -a p5-state-layer -m "P5: State layer" <merge commit> && git push origin p5-state-layer
```

## Clean up
```bash
bash .claude/scripts/worktree.sh list
bash .claude/scripts/worktree.sh clean     # removes only merged worktrees without local changes
```

## Change how it works
- An agent's model, thinking level or instructions: `.claude/agents/<name>.md`.
- The order of the steps, or the limits (two PRs, two fix rounds): `.claude/workflows/*.js`.
- What agents may not do: `.claude/hooks/guard.py`, with a case in `tests/test_agent_workflow.py`.
