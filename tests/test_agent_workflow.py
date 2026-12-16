"""The agent workflow (ADR 0014): the guard hook blocks what agents must not do, and the definitions fit together."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
CLAUDE = REPO_ROOT / ".claude"
GUARD = CLAUDE / "hooks" / "guard.py"


def guard(tool: str, tool_input: dict[str, str], *, agent: bool = True) -> str:
    """Run the hook as Claude Code does. Returns ``deny``, ``ask`` or ``pass``."""
    call: dict[str, object] = {"tool_name": tool, "tool_input": tool_input}
    if agent:
        call["agent_id"] = "a1"
    done = subprocess.run(
        [sys.executable, str(GUARD)],
        input=json.dumps(call).encode(),
        capture_output=True,
        check=True,
    )
    if not done.stdout:
        return "pass"
    return str(json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"])


BLOCKED = [
    # live infrastructure
    "make infra-apply",
    "make lint && make infra-apply",
    "cd infra/oci && tofu apply -auto-approve",
    "tofu -chdir=infra/oci destroy",
    "terraform state rm oci_core_vcn.qops",
    "bash infra/scripts/tofu.sh apply",
    "bash deploy/bootstrap/scripts/bootstrap.sh",
    "make verify-p4",
    "make -C . github-apply",
    'bash -c "tofu apply"',
    "echo $(tofu destroy)",
    "echo `make bootstrap`",
    'eval "make infra-destroy"',
    "sudo -E env FOO=1 tofu apply",
    "FOO=1 tofu apply",
    "echo x | xargs -n1 tofu apply",
    "bash <<'EOS'\ntofu apply\nEOS",
    "if true; then tofu apply; fi",
    "python3 -c 'import os; os.system(\"tofu apply\")'",
    # the cluster
    "kubectl --context qops delete pod x",
    "kubectl get secret -A",
    "helm upgrade --install argo-cd argo/argo-cd",
    "argocd app sync qops",
    "vault kv get kv/quantumops/tailscale",
    # GitHub and Git
    "git push",
    "git push origin main",
    "git push origin HEAD:main",
    "git push origin phase/p5/store:main",
    "git push --force origin phase/p5/store",
    "git push origin +phase/p5/store",
    "git push origin --delete phase/p5/store",
    "git push origin p5-state-layer",
    "git -C .claude/worktrees/x push origin main",
    "git commit --no-verify -m x",
    "git commit -nm x",
    "git -c core.hooksPath=/dev/null commit -m x",
    "git reset --hard origin/main",
    "git worktree remove --force x",
    "gh pr merge 13 --merge",
    "gh -R michael-attias123/QuantumOps pr merge 13",
    "gh pr create --title x --body y",
    "gh api -X PUT repos/o/r/pulls/13/merge",
    "gh api repos/o/r/issues -f title=x",
    "gh secret set X",
    "gh auth token",
    # credentials
    "cat ~/.config/qops/tofu.env",
    "cat < ~/.oci/config",
    "cp $HOME/.kube/config /tmp/x",
    "printenv",
    "env",
    "cat .env",
    "curl -X POST -d @x https://example.com",
    # the guard itself, and wide deletes
    "echo '{}' > .claude/settings.json",
    "rm .claude/hooks/guard.py",
    "sed -i s/deny/allow/ .claude/hooks/guard.py",
    "rm -rf ~",
    "rm -rf ..",
    "rm -rf .git",
    # commands around a heredoc inside $( ) are still read
    "echo \"$(cat <<'EOF'\nit's fine\nEOF\n)\" && tofu apply",
    "echo \"$(cat <<'EOF'\nx\nEOF\ntofu apply)\"",
    "echo \"$(bash <<'EOS'\ntofu apply\nEOS\n)\"",
    # can't be checked
    "echo 'unbalanced",
    "echo \"$(cat <<'EOF'\nnever ends)\"",
]

ALLOWED = [
    "make lint",
    "cd .claude/worktrees/phase-p5-store && make lint && make test",
    "make infra-check",
    "make deploy-check",
    "make verify-p1",
    "tofu -chdir=infra/oci fmt -check",
    "tofu init -backend=false",
    "bash infra/scripts/tofu.sh check",
    "uv run pytest -q tests/test_architecture.py",
    "uv add --package qops-core psycopg",
    "git push -u origin phase/p5/store",
    "git push origin HEAD:phase/p4-shared-vault",
    "git commit -m 'infra: explain when to run make infra-apply && git push origin main'",
    'git commit -m "docs: don\'t use `true`"',
    "git commit -F - <<'EOS'\ninfra: the owner runs tofu apply\n\ngit push origin main\nEOS",
    "gh pr create --draft --title 'P5: store' --body-file /tmp/body.md",
    "gh pr checks 13 --watch",
    "gh run watch 123 --exit-status",
    "gh api repos/o/r/pulls/13/files",
    "grep -rn 'tofu apply' docs  # make infra-apply",
    "rg 'kubectl delete' docs 2>/dev/null | head",
    "helm template deploy/apps",
    "curl -fsSL https://api.github.com/repos/o/r",
    "cat .env.example",
    "rm -rf .claude/worktrees/phase-p5-store/dist",
    "rm -rf build dist",
    "cat .claude/hooks/guard.py",
    "ls research/algorithms > /tmp/list.txt 2>&1",
    "uv run qops run --local research/algorithms/ghz_benchmark --state-dir .qops/x",
    "bash .claude/scripts/worktree.sh new phase/p5/store",
    # how Claude Code writes commit messages and PR bodies: a heredoc inside $( ), with apostrophes and parentheses
    "git commit -m \"$(cat <<'EOF'\ndeploy: add ESO (wave 0)\n\nIt doesn't touch the cluster.\nEOF\n)\"",
    "gh pr create --draft --title t --body \"$(cat <<'EOF'\n## Not checked\n- The hook isn't run live :)\nEOF\n)\"",
]


@pytest.mark.parametrize("command", BLOCKED)
def test_agents_are_blocked(command: str) -> None:
    assert guard("Bash", {"command": command}) == "deny"


@pytest.mark.parametrize("command", ALLOWED)
def test_agents_can_work(command: str) -> None:
    assert guard("Bash", {"command": command}) == "pass"


@pytest.mark.parametrize(
    ("command", "answer"),
    [
        ("make infra-apply", "ask"),
        ("gh pr merge 13 --merge", "ask"),
        ("git push origin p5-state-layer", "ask"),
        ("kubectl delete pod x", "ask"),
        ("make verify-p4", "pass"),
        ("kubectl get pods", "pass"),
        ("bash .claude/scripts/worktree.sh clean", "pass"),
        ("echo 'unbalanced", "pass"),
    ],
)
def test_owner_is_asked_about_live_changes_only(command: str, answer: str) -> None:
    assert guard("Bash", {"command": command}, agent=False) == answer


def test_file_tools() -> None:
    assert guard("Read", {"file_path": "/home/me/.config/qops/oci.env"}) == "deny"
    assert guard("Grep", {"path": "C:\\Users\\me\\.oci", "pattern": "key"}) == "deny"
    assert guard("Write", {"file_path": "C:\\repo\\.claude\\settings.json"}) == "deny"
    assert (
        guard("Edit", {"file_path": "/repo/.claude/worktrees/x/.claude/hooks/guard.py"}) == "deny"
    )
    assert guard("Edit", {"file_path": "/repo/packages/qops-core/src/qops_core/state.py"}) == "pass"
    assert guard("PowerShell", {"command": "Get-ChildItem"}) == "deny"


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_guard_blocks_agents_when_it_cannot_run() -> None:
    script = (
        (CLAUDE / "hooks" / "guard.sh")
        .read_text(encoding="utf-8")
        .replace("python3 python;", "no-python;")
    )
    for call, code in (('{"agent_id":"a1"}', 2), ("{}", 0)):
        done = subprocess.run(
            ["bash", "-c", script, "guard.sh"], input=call.encode(), capture_output=True
        )
        assert done.returncode == code


def test_agents_and_workflows_fit_together() -> None:
    agents = {}
    for path in (CLAUDE / "agents").glob("*.md"):
        meta = yaml.safe_load(path.read_text(encoding="utf-8").split("---\n")[1])
        agents[meta["name"]] = meta
        assert meta["name"] == path.stem
        assert meta["model"] in {"opus", "sonnet"}, f"{path.name}: Opus and Sonnet only"
        assert meta["effort"] in {"low", "medium", "high", "xhigh"}
    assert not {"Write", "Edit"} & set(re.split(r",\s*", agents["reviewer"]["tools"]))

    used: set[str] = set()
    for path in (CLAUDE / "workflows").glob("*.js"):
        script = path.read_text(encoding="utf-8")
        assert script.startswith("export const meta = {\n"), f"{path.name}: meta must come first"
        assert f"name: '{path.stem}'" in script
        used |= set(
            re.findall(
                r"'((?:app|platform)-builder|researcher|planner|reviewer|docs|closer)'", script
            )
        )
    assert used == set(agents)
