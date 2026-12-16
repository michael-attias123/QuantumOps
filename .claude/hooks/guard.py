"""PreToolUse hook: agents can't apply, destroy, merge, push to main or read credentials (ADR 0014).

Claude Code sends each tool call as JSON on stdin. A call made by an agent (``agent_id`` is set) that breaks a rule is
denied. The same call in the owner's own conversation is asked about when it changes something live, and left to the
normal permissions otherwise.

This is a guard rail against mistakes, not a sandbox: a program that an agent writes and runs is not inspected. The
``main`` ruleset and the credentials that agents never get are the real boundary.
"""

from __future__ import annotations

import itertools
import json
import re
import sys
from dataclasses import dataclass

AGENT_BRANCH = re.compile(r"^(refs/heads/)?(phase|chore|docs)/[A-Za-z0-9][A-Za-z0-9._/-]*$")
SECRET_PATH = re.compile(
    r"""\.config/(qops|platform)(/|$) | \.vault-token | \.(oci|ssh|kube)(/|$)
      | (~|\$HOME|\$\{HOME\}|/home/[^/]+|/Users/[^/]+)/\.qops(/|$)
      | \.(tfstate|tfplan)\b | (^|[/=@])\.env(\.(?!example\b)[\w.]+)?$""",
    re.VERBOSE,
)
GUARD_PATH = re.compile(r"\.claude/(hooks(/|$)|settings[\w.]*\.json)|\.git/(hooks|config)")
ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*\+?=")

SHELLS = {"bash", "sh", "zsh", "dash"}
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "time"}
WRAPPERS = {
    "sudo",
    "env",
    "command",
    "exec",
    "nohup",
    "timeout",
    "xargs",
    "nice",
    "stdbuf",
    "uv",
    "uvx",
    "find",
    "watch",
}
WRITERS = {"rm", "mv", "cp", "tee", "sed", "chmod", "truncate", "ln", "install", "dd"}

LIVE_MAKE = re.compile(
    r"^(infra-(apply|rebuild|destroy)|github-apply|bootstrap|seed-secrets|secrets-sync|unseal|oci-bootstrap)$"
)
OWNER_MAKE = re.compile(
    r"^(infra-(plan|init|output)|github-plan|secrets-.*|oci-.*|tailscale-.*|tools.*|prereqs-report|kubeconfig"
    r"|ssh-server|node-status|argocd-.*|verify-p([2-9]|1\d))$"
)
OWNER_SCRIPTS = {
    "bootstrap.sh", "seed-secrets.sh", "verify.sh", "verify-p4.sh", "node.sh", "oci.sh", "tailscale.sh", "tools.sh",
}  # fmt: skip
GH_READ = {
    "pr": {"view", "list", "diff", "checks", "status"},
    "run": {"list", "view", "watch", "download"},
    "issue": {"list", "view"},
    "repo": {"view", "list"},
    "workflow": {"list", "view"},
    "release": {"list", "view"},
    "ruleset": {"list", "view", "check"},
    "auth": {"status"},
}
KUBECTL_READ = {
    "get",
    "describe",
    "logs",
    "version",
    "explain",
    "top",
    "api-resources",
    "diff",
    "kustomize",
}


@dataclass(frozen=True)
class Violation:
    reason: str
    live: bool = True  # changes something outside the checkout: also worth asking the owner about


# --- reading shell commands -------------------------------------------------------------------------------------------


def _closing(text: str, start: int) -> int:
    """Index of the ``)`` that closes a ``$(`` whose body starts at ``start``.

    Heredoc bodies are skipped: their text is data, so an apostrophe or a ``)`` in them doesn't count.
    """
    depth, i, quote = 1, start, ""
    heredocs: list[str] = []
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 1
        elif quote:
            quote = "" if c == quote else quote
        elif (here := re.match(r"<<-?\s*(['\"]?)([\w.-]+)\1", text[i:])) and text[
            i : i + 3
        ] != "<<<":
            heredocs.append(here[2])
            i += here.end() - 1
        elif c == "\n" and heredocs:
            for marker in heredocs:
                found = re.compile(rf"^\t*{re.escape(marker)}[ \t]*$", re.MULTILINE).search(
                    text, i + 1
                )
                if not found:
                    raise ValueError("unterminated heredoc")
                i = found.end() - 1
            heredocs = []
        elif c in "'\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unbalanced $(")


def parse(text: str) -> list[list[str]]:
    """Split shell text into simple commands, including the ones inside ``$(...)``, backticks and shell heredocs.

    Quotes are removed, so quoted text is one word and is never mistaken for a command. A redirection becomes the two
    words ``>`` and its target.
    """
    commands: list[list[str]] = []
    words: list[str] = []
    word: list[str] | None = None
    heredocs: list[tuple[str, bool]] = []
    quote = ""
    i = 0

    def end_word() -> None:
        nonlocal word
        if word is not None:
            words.append("".join(word))
            word = None

    def end_command() -> None:
        nonlocal words
        end_word()
        if words:
            commands.append(words)
        words = []

    while i < len(text):
        c = text[i]
        if quote == "'":
            if c == "'":
                quote = ""
            else:
                assert word is not None
                word.append(c)
        elif c == "\\":
            i += 1
            if i < len(text) and text[i] != "\n":
                word = [*(word or []), text[i]]
        elif c == "$" and text[i + 1 : i + 2] == "(":
            end = _closing(text, i + 2)
            commands.extend(parse(text[i + 2 : end]))
            word = [*(word or []), text[i : end + 1]]
            i = end
        elif c == "`":
            end = text.find("`", i + 1)
            if end < 0:
                raise ValueError("unbalanced backtick")
            commands.extend(parse(text[i + 1 : end]))
            word = [*(word or []), text[i : end + 1]]
            i = end
        elif c == '"':
            quote = "" if quote else '"'
            word = word if word is not None else []
        elif quote:
            assert word is not None
            word.append(c)
        elif c == "'":
            quote = "'"
            word = word if word is not None else []
        elif c == "#" and word is None:
            while i + 1 < len(text) and text[i + 1] != "\n":
                i += 1
        elif (here := re.match(r"<<-?\s*(['\"]?)([\w.-]+)\1", text[i:])) and text[
            i : i + 3
        ] != "<<<":
            end_word()
            heredocs.append((here[2], bool(words) and _name(words[0]) in SHELLS))
            i += here.end() - 1
        elif c == "\n":
            end_command()
            for marker, is_script in heredocs:
                found = re.compile(rf"^\t*{re.escape(marker)}[ \t]*$", re.MULTILINE).search(
                    text, i + 1
                )
                if not found:
                    raise ValueError("unterminated heredoc")
                if is_script:
                    commands.extend(parse(text[i + 1 : found.start()]))
                i = found.end() - 1
            heredocs = []
        elif c in "<>":
            if word is not None and "".join(word).isdigit():
                word = None
            end_word()
            while text[i + 1 : i + 2] in ("<", ">", "|") and text[i + 1 : i + 2]:
                i += 1
            if text[i + 1 : i + 2] == "&":
                i += 1
            words.append(c)
        elif c in ";|&()":
            end_command()
        elif c in " \t\r":
            end_word()
        else:
            word = [*(word or []), c]
        i += 1
    if quote:
        raise ValueError("unbalanced quote")
    end_command()
    return commands


def _name(word: str) -> str:
    return re.sub(r"\.exe$", "", word.replace("\\", "/").rsplit("/", 1)[-1])


# --- rules ------------------------------------------------------------------------------------------------------------


def check_git(args: list[str]) -> Violation | None:
    while args and args[0].startswith("-"):
        if "hookspath" in " ".join(args[:2]).lower():
            return Violation("git hooks stay on")
        args = args[2:] if args[0] in {"-C", "-c", "--git-dir", "--work-tree"} else args[1:]
    if not args:
        return None
    sub, rest = args[0], args[1:]
    flags = [a for a in rest if a.startswith("-")]
    names = [a for a in rest if not a.startswith("-")]
    if sub == "push":
        extra = [
            f for f in flags if f not in {"-u", "--set-upstream", "-q", "--quiet", "--progress"}
        ]
        targets = [n.rsplit(":", 1)[-1] for n in names[1:]]
        if (
            extra
            or names[:1] != ["origin"]
            or not targets
            or any(n.startswith((":", "+")) for n in names[1:])
        ):
            return Violation(
                "push only as `git push -u origin <branch>`, with no force, delete or tag flags"
            )
        if not all(AGENT_BRANCH.match(t) for t in targets):
            return Violation(
                "push only to a phase/, chore/ or docs/ branch, never to main or a tag"
            )
    if sub == "commit" and any(
        f == "--no-verify" or re.match(r"^-[a-zA-Z]*n", f) for f in flags if f != "--no-edit"
    ):
        return Violation("commit hooks stay on: fix what they report", live=False)
    destroys = (
        (sub == "reset" and "--hard" in flags)
        or sub in {"clean", "update-ref", "filter-branch", "filter-repo"}
        or (sub == "branch" and any(f in {"-D", "-d", "--delete", "-f", "--force"} for f in flags))
        or (sub == "worktree" and names[:1] in (["remove"], ["prune"]))
        or (sub == "stash" and names[:1] in (["drop"], ["clear"]))
        or (sub in {"checkout", "switch"} and any(f in {"-f", "--force"} for f in flags))
    )
    if destroys:
        return Violation(f"`git {sub}` here can delete work that isn't pushed", live=False)
    if (sub == "remote" and names[:1] not in ([], ["show"], ["get-url"])) or (
        sub == "config" and len(names) > 1
    ):
        return Violation("the repository's remotes and Git config stay as they are", live=False)
    return None


def check_gh(args: list[str]) -> Violation | None:
    words: list[str] = []
    skip = False
    for a in args:
        if skip:
            skip = False
        elif a in {"-R", "--repo", "--hostname"}:
            skip = True
        else:
            words.append(a)
    group = words[0] if words else ""
    action = words[1] if len(words) > 1 else ""
    if group in {"", "--version", "--help", "help", "search", "status"}:
        return None
    if group == "api":
        for n, a in enumerate(words):
            method = words[n + 1] if a in {"-X", "--method"} and n + 1 < len(words) else ""
            method = method or (
                a[2:]
                if re.match(r"^-X.", a)
                else a.partition("=")[2]
                if a.startswith("--method=")
                else ""
            )
            if (method and method.upper() != "GET") or re.match(
                r"^(-f|-F|--field|--raw-field|--input)", a
            ):
                return Violation("`gh api` is read-only for agents")
        return None
    if action in GH_READ.get(group, set()):
        return None
    if group == "pr" and action == "create":
        return (
            None
            if "--draft" in words or "-d" in words
            else Violation("open PRs as drafts: add --draft")
        )
    if group == "pr" and action in {"edit", "comment"}:
        return None
    if group == "pr" and action == "merge":
        return Violation("the owner merges PRs")
    if group == "auth":
        return Violation("GitHub tokens and logins are the owner's")
    return Violation(f"`gh {group} {action}` changes GitHub: it's the owner's step")


def check_tofu(args: list[str]) -> Violation | None:
    names = [a for a in args if not a.startswith("-")]
    sub = names[0] if names else ""
    if sub in {"", "fmt", "validate", "test", "version"} or (
        sub == "init" and "-backend=false" in args
    ):
        return None
    if sub in {"plan", "show", "output", "init", "providers", "graph"}:
        return Violation(f"`tofu {sub}` needs real credentials: use `make infra-check`", live=False)
    return Violation(f"`tofu {sub}` changes real infrastructure: it's the owner's step")


def check_kubectl(args: list[str]) -> Violation | None:
    read = next((a for a in args if a in KUBECTL_READ), None)
    if read in {"kustomize", "explain"} or "--client" in args:
        return None
    if read and not any("secret" in a.lower() for a in args):
        return Violation(
            "agents don't use the live cluster: the owner runs `make verify-pN`", live=False
        )
    return Violation("the cluster changes only through Git, and its secrets stay in it")


def check_rm(args: list[str]) -> Violation | None:
    recursive = any(re.match(r"^-[a-zA-Z]*[rR]|^--recursive", a) for a in args)
    for target in (a for a in args if not a.startswith("-")):
        scratch = re.search(r"\.claude/worktrees/[^/]+/.|^/tmp/.", target) and ".." not in target
        outside = (
            re.match(r"^([/~$*]|[A-Za-z]:|\.{1,2}/?$)", target)
            or ".." in target
            or re.search(r"(^|/)\.git/?$", target)
        )
        if recursive and outside and not scratch:
            return Violation(f"recursive delete of `{target}`", live=False)
    return None


def check_command(words: list[str]) -> Violation | None:
    """Check one simple command."""
    while words and (words[0] in KEYWORDS or ASSIGNMENT.match(words[0])):
        words = words[1:]
    if not words:
        return None
    name, args = _name(words[0]), words[1:]

    for word in words:
        if SECRET_PATH.search(word.replace("\\", "/")):
            return Violation(f"`{word}` holds credentials or state", live=False)
    redirected = [b for a, b in itertools.pairwise(words) if a == ">"]
    touched = args if name in WRITERS else redirected
    if any(GUARD_PATH.search(w.replace("\\", "/")) for w in touched):
        return Violation(
            "the guard, its settings and the Git hooks are the owner's to change", live=False
        )
    args = [a for a in args if a not in {"<", ">"}]

    if name in SHELLS:
        for n, a in enumerate(args):
            if re.match(r"^-[a-z]*c$", a) and n + 1 < len(args):
                return check_text(args[n + 1])
        script = next((n for n, a in enumerate(args) if not a.startswith("-")), None)
        return check_command(args[script:]) if script is not None else None
    if name == "eval":
        return check_text(" ".join(args))
    if name in WRAPPERS:
        if name == "env" and not args:
            return Violation("`env` prints credentials", live=False)
        for n, a in enumerate(args):
            if not a.startswith("-") and (found := check_command(args[n:])):
                return found
        return None
    if name in {"python", "python3", "node", "perl", "ruby"}:
        code = " ".join(args)
        risky = r"(tofu|terraform)\W+(apply|destroy)|gh\W+pr\W+merge|git\W+push|kubectl\W+(apply|delete)"
        return (
            Violation("run that command directly, so it can be checked")
            if re.search(risky, code)
            else None
        )

    if name == "git":
        return check_git(args)
    if name == "gh":
        return check_gh(args)
    if name in {"tofu", "terraform"}:
        return check_tofu(args)
    if name == "tofu.sh":
        if args[:1] in (["check"], []):
            return None
        live = args[0] in {"apply", "destroy", "rebuild"}
        return Violation(
            f"`tofu.sh {args[0]}` uses real credentials: it's the owner's step", live=live
        )
    if name == "make":
        for target in args:
            if LIVE_MAKE.match(target):
                return Violation(f"`make {target}` changes live systems: it's the owner's step")
            if OWNER_MAKE.match(target):
                return Violation(
                    f"`make {target}` uses the owner's credentials or the live cluster", live=False
                )
        return None
    if name == "kubectl":
        return check_kubectl(args)
    if name == "helm":
        offline = {
            "lint",
            "template",
            "repo",
            "dependency",
            "dep",
            "show",
            "search",
            "pull",
            "version",
        }
        sub = next((a for a in args if not a.startswith("-")), "version")
        return None if sub in offline else Violation(f"`helm {sub}` uses the live cluster")
    if name in {"vault", "oci", "argocd", "tailscale", "ssh", "scp"}:
        return Violation(
            f"`{name}` reaches live systems: it's the owner's step", live=name != "ssh"
        )
    if name in OWNER_SCRIPTS:
        return Violation(f"`{name}` uses the owner's credentials or the live cluster")
    if name == "worktree.sh" and args[:1] == ["clean"]:
        return Violation("the owner cleans up worktrees", live=False)
    if name == "printenv":
        return Violation("`printenv` prints credentials", live=False)
    if name in {"curl", "wget"}:
        sends = (
            r"^(-d|-F|-T|--data.*|--form.*|--json|--upload-file|--post-.*|--body-.*|--method=.*)"
        )
        posts = any(
            a in {"-X", "--request"} and b.upper() != "GET" for a, b in itertools.pairwise(args)
        )
        if posts or any(re.match(sends, a) for a in args):
            return Violation("agents only read from the web")
    if name == "rm":
        return check_rm(args)
    return None


def check_text(text: str) -> Violation | None:
    return next((v for c in parse(text) if (v := check_command(c))), None)


def check_tool(tool: str, data: dict[str, object], is_agent: bool) -> Violation | None:
    if tool in {"Bash", "PowerShell"}:
        if tool == "PowerShell" and is_agent:
            return Violation("agents use the Bash tool", live=False)
        try:
            return check_text(str(data.get("command", "")))
        except ValueError as error:
            return Violation(
                f"the command can't be checked ({error}): split it or simplify it", live=False
            )
    path = str(
        data.get("file_path") or data.get("path") or data.get("notebook_path") or ""
    ).replace("\\", "/")
    if SECRET_PATH.search(path):
        return Violation(f"`{path}` holds credentials or state", live=False)
    if tool in {"Write", "Edit", "NotebookEdit"} and GUARD_PATH.search(path):
        return Violation(
            "the guard, its settings and the Git hooks are the owner's to change", live=False
        )
    return None


def decide(call: dict[str, object]) -> dict[str, object] | None:
    """The hook's answer for one tool call, or ``None`` to leave it to the normal permissions."""
    is_agent = bool(call.get("agent_id"))
    data = call.get("tool_input")
    found = check_tool(
        str(call.get("tool_name", "")), data if isinstance(data, dict) else {}, is_agent
    )
    if not found or not (is_agent or found.live):
        return None
    advice = " Don't look for another way: put it under the owner's steps." if is_agent else ""
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny" if is_agent else "ask",
            "permissionDecisionReason": f"QuantumOps guard: {found.reason}.{advice}",
        }
    }


def main() -> int:
    answer = decide(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    if answer:
        print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
