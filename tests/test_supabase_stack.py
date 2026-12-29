"""infra/scripts/tofu.sh for the supabase stack, with stub `vault`, `curl` and `tofu` commands.

The stack must refuse anything but the free plan before OpenTofu runs, and must never print the account token.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "infra" / "scripts" / "tofu.sh"
TOKEN = "sbp_never_printed"  # gitleaks:allow (fake, for tests)

STUBS = {
    "vault": '[[ "$STUB_VAULT" == "ok" ]] && printf %s "$STUB_TOKEN"',
    "curl": r"""
cat > /dev/null
for url in "$@"; do :; done
case "$url" in
  */organizations) echo "$STUB_ORGS" ;;
  */organizations/*) echo "{\"plan\":\"$STUB_PLAN\"}" ;;
esac""",
    "tofu": 'echo "org=${TF_VAR_organization_id:-} $*" >> "$STUB_LOG"',
}

pytestmark = pytest.mark.skipif(shutil.which("jq") is None, reason="needs jq")


class Stack:
    def __init__(self, tmp_path: Path) -> None:
        self.log = tmp_path / "tofu.log"
        bin_dir, config = tmp_path / "bin", tmp_path / "config"
        bin_dir.mkdir()
        config.mkdir()
        for name, body in STUBS.items():
            stub = bin_dir / name
            stub.write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8")
            stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
        (config / "oci.env").write_text(
            "QOPS_STATE_BUCKET=b\nQOPS_OCI_REGION=r\nQOPS_OCI_NAMESPACE=n\n", encoding="utf-8"
        )
        (config / "tofu.env").write_text(
            "TF_VAR_state_passphrase=test-passphrase-not-secret\n", encoding="utf-8"
        )
        self.env = {
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "QOPS_CONFIG_DIR": str(config),
            "QOPS_STACK": "supabase",
            "STUB_LOG": str(self.log),
            "STUB_TOKEN": TOKEN,
            "STUB_VAULT": "ok",
            "STUB_PLAN": "free",
            "STUB_ORGS": '[{"slug":"only-org"}]',
        }

    def run(self, command: str, **env: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["bash", str(SCRIPT), command],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert TOKEN not in result.stdout + result.stderr
        return result

    def calls(self) -> str:
        return self.log.read_text(encoding="utf-8") if self.log.exists() else ""


@pytest.fixture
def stack(tmp_path: Path) -> Stack:
    return Stack(tmp_path)


def test_free_plan_goes_ahead_with_the_only_organization(stack: Stack) -> None:
    result = stack.run("output")
    assert result.returncode == 0, result.stderr
    assert "org=only-org" in stack.calls()


@pytest.mark.parametrize("plan", ["pro", "team", ""])
def test_any_other_plan_stops_before_opentofu(stack: Stack, plan: str) -> None:
    result = stack.run("plan", STUB_PLAN=plan)
    assert result.returncode != 0
    assert "only runs on 'free'" in result.stderr
    assert stack.calls() == ""


def test_two_organizations_need_a_choice(stack: Stack) -> None:
    orgs = '[{"slug":"one"},{"slug":"two"}]'
    result = stack.run("output", STUB_ORGS=orgs)
    assert result.returncode != 0
    assert "QOPS_SUPABASE_ORG" in result.stderr
    assert stack.calls() == ""
    assert stack.run("output", STUB_ORGS=orgs, QOPS_SUPABASE_ORG="two").returncode == 0
    assert "org=two" in stack.calls()


def test_missing_vault_login_says_what_to_do(stack: Stack) -> None:
    result = stack.run("plan", STUB_VAULT="denied")
    assert result.returncode != 0
    assert "make vault-login" in result.stderr
    assert stack.calls() == ""


def test_destroy_is_refused(stack: Stack) -> None:
    result = stack.run("destroy")
    assert result.returncode != 0
    assert "never destroyed" in result.stderr
    assert stack.calls() == ""
