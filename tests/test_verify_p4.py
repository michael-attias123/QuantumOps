"""Drive deploy/bootstrap/scripts/verify-p4.sh against stub `kubectl` and `curl`.

The script's delete test removes the only copy of the Tailscale operator's OAuth Secret. It must run only when the
checks before it prove that ESO can recreate the Secret from Vault.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "deploy" / "bootstrap" / "scripts" / "verify-p4.sh"

KUBECTL_STUB = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG"
ready='{"status":{"conditions":[{"type":"Ready","status":"True","reason":"Valid"}]}}'
synced='{"status":{"conditions":[{"type":"Ready","status":"True","reason":"SecretSynced"}]}}'
case "$*" in
  *"get clustersecretstore vault"*) echo "$ready" ;;
  *"get externalsecret operator-oauth"*) echo "$synced" ;;
  *"get secret operator-oauth -o jsonpath"*) echo "ExternalSecret" ;;
  *"get secret operator-oauth"*) exit 0 ;;
  *) exit 0 ;;
esac
"""

CURL_STUB = r"""#!/usr/bin/env bash
if [[ "$STUB_VAULT" == "up" ]]; then echo '{"initialized":true,"sealed":false}'; else exit 7; fi
"""


def _write_stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    if shutil.which("jq") is None or shutil.which("bash") is None:
        pytest.skip("bash and jq are required")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_stub(bin_dir, "kubectl", KUBECTL_STUB)
    _write_stub(bin_dir, "curl", CURL_STUB)
    log = tmp_path / "calls.log"
    log.touch()
    return {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path / "home"),
        "STUB_LOG": str(log),
        "STUB_VAULT": "up",
    }


def _run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60, check=False
    )


def _calls(env: dict[str, str]) -> str:
    return Path(env["STUB_LOG"]).read_text()


def test_all_healthy_runs_the_delete_test_and_passes(env: dict[str, str]) -> None:
    result = _run(env)
    assert result.returncode == 0, result.stderr
    assert "delete secret operator-oauth" in _calls(env)
    assert "P4 checks passed" in result.stdout


def test_vault_down_never_deletes_the_secret(env: dict[str, str]) -> None:
    env["STUB_VAULT"] = "down"
    result = _run(env)
    assert result.returncode != 0
    assert "delete" not in _calls(env)
    assert "skipped the delete test" in result.stderr
