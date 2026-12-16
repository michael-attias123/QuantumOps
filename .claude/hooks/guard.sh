#!/usr/bin/env bash
# Runs guard.py with whatever Python this computer has. If it can't run, an agent's call is blocked (exit 2) and the
# owner's own call goes through the normal permission prompts.
set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
call="$(cat)"

for python in python3 python; do
  # On Windows `python3` can be a Microsoft Store stub that exists but doesn't run. f-strings and := need 3.10+ here.
  if "$python" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    if printf '%s' "$call" | "$python" "$here/guard.py"; then exit 0; fi
    break
  fi
done

if [[ "$call" == *'"agent_id"'* ]]; then
  echo "QuantumOps guard could not check this call (it needs Python 3.10+). Agents are blocked until it runs." >&2
  exit 2
fi
exit 0
